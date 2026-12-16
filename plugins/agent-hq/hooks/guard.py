#!/usr/bin/env python3
"""agent-hq core guardrails — a PreToolUse command hook (matcher `Bash|Read`). Python ≥ 3.9 stdlib.

Hook protocol (Claude Code hooks reference, https://code.claude.com/docs/en/hooks.md, checked 2026-12-14):
- stdin carries one JSON object. Common fields: session_id, transcript_path, cwd, permission_mode,
  hook_event_name; PreToolUse adds tool_name, tool_input, tool_use_id.
- `agent_id` and `agent_type` are common input fields too. `agent_type` is the agent name (e.g. "Explore",
  or "agent-hq:reviewer" for a plugin agent); it is present when the hook fires inside a subagent (or the
  session runs with --agent; the subagent's type wins). The main session has no agent_type.
- tool_input: Bash -> {command, description, timeout, run_in_background}; Read -> {file_path, offset?, limit?}.
- Deny: exit 0 and print
  {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                          "permissionDecisionReason": "..."}}
  Exit 0 without output = no decision (normal permission flow).
- Hook commands get CLAUDE_PROJECT_DIR / CLAUDE_PLUGIN_ROOT as env vars and inherit the session env, so an
  override must be set in the session env; for Bash it may also be written into the command itself.

Rules (commands only count in command position: start of the command or after ;, &&, ||, |, $( or a
backtick; quoted text and heredoc bodies never count, so a commit message may mention any of them)
  (a) deny `git commit|push --no-verify` (and `git commit -n`), `gh pr merge`, `gh pr ready` (`--undo` passes)
  (b) deny `pkill`, `killall`, and `lsof -t…` without `-sTCP:LISTEN`
  (c) read brake, only with a profile: subagents whose agent_type (`role` or `plugin:role`) is in
      [guardrails] read_only_roles may not Read a text file longer than read_max_lines without offset/limit,
      nor `cat` such a file without a pipe. Images, PDFs and notebooks are exempt.
      Override: AGENT_HQ_ALLOW_FULL_READ=1.
  (d) bot-review round cap: deny `git push` when `git config branch.<branch>.botRound` (set by the
      pr-shepherd before the fix push of round n) is above [review] max_rounds (default 3 without profile).
      Override: AGENT_HQ_ALLOW_BOT_ROUND=1.
  (e) API writes ask first: a `gh api` call that writes (an explicit -X/--method POST|PUT|PATCH|DELETE in any
      position or form: `-X POST`, `-XPOST`, `--method POST`, `--method=POST`; or an implicit POST through
      -f/-F/--field/--raw-field/--input without an explicit GET/HEAD) returns a PreToolUse "ask" decision naming
      the endpoint, unless the endpoint starts with a path prefix from profile [external_effects] api_allow.
      A method or endpoint in quotes cannot be checked and counts as a write.
  (f) push gate, only with a profile that has [[gates]] for the repo: deny `git push` and `gh pr create` unless the
      gate record of `gates.py run` is green for HEAD; the first push of a branch also needs the handoff gates.
      Pushes of a base branch, of tags only, deletions and dry runs pass. Profile [loop] enforce = "warn" lets the
      push through with a notice, "off" disables the rule. Override: AGENT_HQ_ALLOW_UNGATED_PUSH=1.
  Without a profile only (a), (b), (d) with the default cap and (e) with an empty allow-list apply.

Other harnesses (`--harness codex|opencode`, see process/harness.md) send the same JSON. They cannot "ask": there (e)
denies, and the lead repeats the call with AGENT_HQ_ALLOW_API_WRITE=1 after the owner's yes in the chat.

The guard fails open: malformed input or an internal error never blocks a tool call.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any, Optional

READ_OVERRIDE = "AGENT_HQ_ALLOW_FULL_READ"
BOT_OVERRIDE = "AGENT_HQ_ALLOW_BOT_ROUND"
PUSH_OVERRIDE = "AGENT_HQ_ALLOW_UNGATED_PUSH"
API_OVERRIDE = "AGENT_HQ_ALLOW_API_WRITE"
DEFAULT_MAX_ROUNDS = 3
SCAN_CAP_BYTES = 2 * 1024 * 1024
CHUNK = 64 * 1024
NEVER_BRAKED = re.compile(r"\.(png|jpe?g|gif|webp|bmp|ico|tiff?|heic|avif|svg|pdf|ipynb)$", re.I)
WRAPPERS = {"sudo", "env", "command", "exec", "nohup", "time", "nice", "xargs", "!"}
REDIRECT_OPS = {">", ">>", "<", "2>", "2>>", "&>", ">&", "1>"}


# ---------------------------------------------------------------- shell parsing

def strip_heredocs(cmd: str) -> str:
    """Drop heredoc bodies (`<<EOF … EOF`, `<<'EOF'`, `<<-EOF`): their text is data, not commands."""
    out, pending = [], []  # type: list, list
    for line in cmd.split("\n"):
        if pending:
            if line.strip() == pending[0]:
                pending.pop(0)
            continue
        out.append(line)
        pending += [m[1] for m in re.findall(r"(?<!<)<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1", line)]
    return "\n".join(out)


def strip_quoted(cmd: str) -> str:
    """Blank out quoted strings so text inside commit messages or echo arguments never counts as a command."""
    return re.sub(r"'[^']*'|\"(?:\\.|[^\"\\])*\"", "''", cmd)


def command_segments(command: str) -> list:
    """Word lists of the simple commands in `command`: split at ;, &&, ||, |, newlines, $( and backticks, with
    heredoc bodies and quoted text removed, and leading VAR=value assignments, wrappers (sudo, env, xargs …)
    and redirections dropped. Only words in command position are therefore checked by the rules."""
    text = strip_quoted(strip_heredocs(command))
    out = []
    for part in re.split(r"&&|\|\||;|\||\n|\$\(|`|\(|\)", text):
        words, skip = [], False
        for w in part.split():
            if skip:
                skip = False
                continue
            if w in REDIRECT_OPS:
                skip = True
                continue
            if w == "&" or re.match(r"^\d*[<>]", w):
                continue
            words.append(w)
        while words and (re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]) or words[0] in WRAPPERS):
            words.pop(0)
        if words:
            out.append(words)
    return out


def git_subcommand(words: list) -> tuple:
    """(subcommand, -C dir) of a `git …` word list, else (None, None)."""
    if not words or words[0] != "git":
        return None, None
    i, cdir = 1, None
    while i < len(words) and words[i].startswith("-"):
        if words[i] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace"):
            if words[i] == "-C" and i + 1 < len(words):
                cdir = words[i + 1]
            i += 2
        else:
            i += 1
    return (words[i] if i < len(words) else None), cdir


def deny(reason: str) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": f"agent-hq guard: {reason}"}}


def ask(reason: str) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                   "permissionDecisionReason": f"agent-hq guard: {reason}"}}


# ---------------------------------------------------------------- (a) + (b): command rules

LSOF_T = re.compile(r"-[a-rt-zA-Z]*t[a-zA-Z]*(?::\S*)?")  # -t, -ti, -nti, -ti:3000; not -sTCP:…


def command_rule(command: str) -> Optional[str]:
    """Deny reason for a Bash command under rules (a) and (b), else None."""
    for words in command_segments(command):
        head = os.path.basename(words[0])
        sub, _ = git_subcommand(words)
        if sub in ("commit", "push"):
            short_n = sub == "commit" and any(re.fullmatch(r"-[a-zA-Z]*n[a-zA-Z]*", w) for w in words[2:])
            if "--no-verify" in words or short_n:
                return ("--no-verify is blocked: do not bypass git hooks. Fix what the hook reports "
                        "(e.g. reinstall dependencies, format your own files) and commit/push again.")
        if head == "gh" and len(words) >= 3 and words[1] == "pr":
            if words[2] == "merge":
                return ("gh pr merge is blocked: merging is the owner's decision. "
                        "Report the PR as ready for their review instead.")
            if words[2] == "ready" and "--undo" not in words:
                return ("gh pr ready is blocked: PRs stay draft until the owner releases them. "
                        "Report the PR link and its state instead.")
        if head in ("pkill", "killall"):
            return ("pkill/killall is blocked: it also kills processes you did not start (e.g. the owner's dev "
                    "server). Stop only the PID you recorded when you started the process: kill <pid>.")
        if head == "lsof" and any(LSOF_T.fullmatch(w) for w in words[1:]) and "-sTCP:LISTEN" not in words:
            return ("lsof -t without -sTCP:LISTEN also returns clients (e.g. browsers) connected to the port. "
                    "Use only listening PIDs: lsof -ti tcp:<port> -sTCP:LISTEN.")
    return None


# ---------------------------------------------------------------- (e): gh api writes ask first

WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
API_FIELD_FLAGS = {"-f", "-F", "--field", "--raw-field", "--input"}
API_VALUE_FLAGS = {"-H", "--header", "-q", "--jq", "-t", "--template", "-p", "--preview", "--hostname", "--cache"}
QUOTED = "''"  # what strip_quoted leaves of a quoted word


def gh_api_write(words: list) -> Optional[tuple]:
    """(method, endpoint) if the word list is a writing `gh api` call, else None. A quoted method or endpoint
    (blanked by strip_quoted) cannot be checked: it counts as a write, its endpoint as None."""
    if len(words) < 2 or os.path.basename(words[0]) != "gh" or words[1] != "api":
        return None
    method, implicit, endpoint = None, False, None
    args, i = words[2:], 0
    while i < len(args):
        w = args[i]
        if w in ("-X", "--method"):
            method = args[i + 1] if i + 1 < len(args) else ""
            i += 2
            continue
        m = re.fullmatch(r"-X(.+)|--method=(.*)", w)
        if m:
            method = (m.group(1) or m.group(2) or "").lstrip("=")
        elif w in API_FIELD_FLAGS:
            implicit = True
            i += 2
            continue
        elif re.match(r"(--field|--raw-field|--input)=", w) or re.fullmatch(r"-[fF].+", w):
            implicit = True
        elif w in API_VALUE_FLAGS:
            i += 2
            continue
        elif not w.startswith("-") and endpoint is None:
            endpoint = w
        i += 1
    if method is not None:
        method = method.upper()
        if method != QUOTED and method not in WRITE_METHODS:
            return None
        method = method if method != QUOTED else "a quoted method"
    elif implicit:
        method = "POST"
    else:
        return None
    return method, (None if endpoint in (None, QUOTED) else endpoint)


def api_allowed(endpoint: Optional[str], allow: list) -> bool:
    """True if endpoint starts with one of the allow-list path prefixes (at a path boundary, leading / ignored)."""
    if not endpoint:
        return False
    ep = endpoint.lstrip("/")
    for prefix in allow:
        p = str(prefix).strip().lstrip("/").rstrip("/")
        if p and (ep == p or ep.startswith(p + "/") or ep.startswith(p + "?")):
            return True
    return False


def api_ask_reason(command: str, allow: list) -> Optional[str]:
    for words in command_segments(command):
        hit = gh_api_write(words)
        if hit is None:
            continue
        method, endpoint = hit
        if api_allowed(endpoint, allow):
            continue
        target = endpoint or "an endpoint in quotes"
        return (f"gh api {method} to {target} writes to another system. It is an external effect: it runs only "
                "with the owner's explicit yes. To allow an endpoint for good, add its path prefix to "
                "[external_effects] api_allow in .agent-hq/profile.toml.")
    return None


def api_writes(command: str) -> bool:
    return any(gh_api_write(w) is not None for w in command_segments(command))


# ---------------------------------------------------------------- (d): bot-review round cap

def push_dirs(command: str, cwd: Path) -> list:
    """Checkouts the command pushes from (`git push`, `git -C <dir> push`, `cd <dir> && git push`)."""
    dirs, base = [], cwd
    for words in command_segments(command):
        if words[0] == "cd" and len(words) > 1:
            base = base / words[1]
            continue
        sub, cdir = git_subcommand(words)
        if sub == "push":
            dirs.append((base / cdir) if cdir else base)
    return dirs


def _git(cwd: Path, *args: str) -> str:
    try:
        res = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return ""
    return res.stdout.strip() if res.returncode == 0 else ""


def bot_round_reason(command: str, cwd: Path, max_rounds: int) -> Optional[str]:
    if os.environ.get(BOT_OVERRIDE) == "1" or f"{BOT_OVERRIDE}=1" in command:
        return None
    for d in push_dirs(command, cwd):
        branch = _git(d, "symbolic-ref", "--short", "-q", "HEAD")  # empty when detached / not a repo
        if not branch:
            continue
        try:
            rnd = int(_git(d, "config", "--get", f"branch.{branch}.botRound") or 0)
        except ValueError:
            continue
        if rnd > max_rounds:
            return (f"branch {branch} is at bot-review round {rnd}, above the cap of {max_rounds} "
                    "([review] max_rounds). Stop fixing bot findings and report what is left to the owner. "
                    f"Push again only after their explicit okay, with {BOT_OVERRIDE}=1 "
                    f"(counter: git config branch.{branch}.botRound).")
    return None


# ---------------------------------------------------------------- (f): push gate

def push_targets(command: str, cwd: Path) -> list:
    """[(kind, folder)] of every `git push` (kind push) and `gh pr create` (kind pr) in the command. Unlike
    `push_dirs` it keeps quoted folders and resolves variables set in the same command. A push that moves no
    branch (--delete, --dry-run, --tags) does not count."""
    text = strip_heredocs(command)
    known = {m[1]: m[2].strip("\"'") for m in re.finditer(r"(?:^|[;&\n]\s*)([A-Za-z_]\w*)=(\"[^\"]*\"|'[^']*'|[^\s;&]+)", text)}
    quoted: list = []

    def keep(m) -> str:
        quoted.append(m.group(0)[1:-1])
        return f"\x01{len(quoted) - 1}\x01"

    def value(word: str) -> str:
        word = re.sub("\x01(\\d+)\x01", lambda m: quoted[int(m[1])], word)
        word = re.sub(r"\$(?:\{(\w+)\}|(\w+))", lambda m: known.get(m[1] or m[2], m[0]), word)
        return os.path.expanduser(os.path.expandvars(word))

    out, here = [], cwd
    for words in command_segments(re.sub(r"'[^']*'|\"(?:\\.|[^\"\\])*\"", keep, text)):
        if words[0] == "cd" and len(words) > 1:
            here = here / value(words[1])
            continue
        sub, cdir = git_subcommand(words)
        if sub == "push" and not {"-d", "--delete", "-n", "--dry-run", "--tags"} & set(words):
            out.append(("push", here / value(cdir) if cdir else here))
        elif words[:3] == ["gh", "pr", "create"]:
            out.append(("pr", here))
    return out


def load_gates():
    """scripts/gates.py as a module (it brings its own profile module)."""
    folder = str(Path(__file__).resolve().parent.parent / "scripts")
    if folder not in sys.path:
        sys.path.insert(0, folder)
    import gates
    return gates


def push_gate(command: str, cwd: Path, agent: Optional[str] = None) -> Optional[dict]:
    if not re.search(r"\bpush\b|\bcreate\b", command):
        return None
    targets = [(kind, d) for kind, d in push_targets(command, cwd) if d.is_dir()]
    if not targets:
        return None
    gates = load_gates()
    notices = []
    for kind, folder in targets:
        branch = _git(folder, "symbolic-ref", "--short", "-q", "HEAD")
        if not branch:
            continue
        wt = gates.toplevel(folder)
        prof = gates.profile_for(wt)
        if prof is None or prof.enforce == "off" or not gates.jobs_for(prof, wt, None, True):
            continue
        repo = prof.checkout_repos(wt)[0][0]
        if branch == repo["base"]:
            continue
        remote = repo.get("remote") or "origin"
        is_first = kind == "push" and not _git(folder, "rev-parse", "--verify", "--quiet", f"refs/remotes/{remote}/{branch}")
        ok, why = gates.verdict(wt, is_first, prof)
        is_override = os.environ.get(PUSH_OVERRIDE) == "1" or f"{PUSH_OVERRIDE}=1" in command
        decision = "allow" if ok else "override" if is_override else "warn" if prof.enforce == "warn" else "deny"
        gates.append_log(prof, "push-gate.jsonl", {"kind": kind, "wt": str(wt), "branch": branch, "agent": agent or "main",
                                                   "decision": decision, "why": why})
        run = f"python3 {gates.__file__} run --wt {shlex.quote(str(wt))}{' --handoff' if is_first else ''}"
        if decision == "deny":
            return deny(f"push gate: {why}. Run the gates for HEAD first: `{run}` (red: give the output to the role it "
                        f"names, commit the fix, run them again). Only with the owner's explicit okay: {PUSH_OVERRIDE}=1.")
        if decision == "warn":
            notices.append(f"agent-hq guard: pushed without green gates ({why}). Run `{run}`.")
    return {"systemMessage": "\n".join(notices)} if notices else None


# ---------------------------------------------------------------- (c): read brake

def load_profile(cwd: str):
    """The project profile or None (no profile found, or it is invalid: then only the profile-free rules apply)."""
    path = Path(__file__).resolve().parent.parent / "scripts" / "profile.py"
    try:
        spec = importlib.util.spec_from_file_location("agent_hq_profile", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
        for start in [s for s in (cwd, os.environ.get("CLAUDE_PROJECT_DIR")) if s]:
            prof = mod.Profile.for_checkout(Path(start))
            if prof is not None:
                return prof
    except Exception as e:  # invalid profile: fall back to the profile-free rules
        print(f"agent-hq guard: profile ignored ({e})", file=sys.stderr)
    return None


def is_read_only_role(agent_type: Optional[str], roles: list) -> bool:
    if not agent_type:
        return False
    name = re.sub(r"^agent-hq[:-]", "", agent_type)  # agent-hq:reviewer, outside Claude Code agent-hq-reviewer
    return bool({agent_type, name, name.rsplit(":", 1)[-1]} & set(roles))


def exceeds_lines(path: Path, max_lines: int) -> bool:
    """True if the text file has more than max_lines lines (stops early; binary files count as False)."""
    try:
        size = path.stat().st_size
        if size <= max_lines:
            return False
        newlines, read, last = 0, 0, b""
        with path.open("rb") as f:
            while True:
                if read >= SCAN_CAP_BYTES:
                    return True
                chunk = f.read(CHUNK)
                if not chunk:
                    break
                if read == 0 and b"\0" in chunk[:8192]:
                    return False
                read += len(chunk)
                newlines += chunk.count(b"\n")
                if newlines > max_lines:
                    return True
                last = chunk[-1:]
        return newlines + (1 if last and last != b"\n" else 0) > max_lines
    except OSError:
        return False


def whole_read_path(tool_input: dict) -> Optional[str]:
    if tool_input.get("offset") is not None or tool_input.get("limit") is not None:
        return None
    p = tool_input.get("file_path")
    return p if isinstance(p, str) and p and not NEVER_BRAKED.search(p) else None


def cd_prefix(command: str) -> Optional[str]:
    m = re.match(r"^\s*cd\s+(\"[^\"]+\"|'[^']+'|\S+)\s*&&", command)
    return m.group(1).strip("\"'") if m else None


def cat_targets(command: str) -> list:
    """Files a plain `cat <file>` prints whole (no pipe, redirect or substitution in its segment)."""
    files = []
    for seg in re.split(r"&&|\|\||;|\n", strip_heredocs(command)):
        m = re.match(r"^\s*cat\s+(.+?)\s*$", seg)
        if not m:
            continue
        args = m.group(1)
        if re.search(r"[|<>`]|\$\(", args):
            continue
        try:
            words = shlex.split(args)
        except ValueError:
            continue
        files += [w for w in words if w and not w.startswith("-") and not NEVER_BRAKED.search(w)]
    return files


def full_read_reason(path: str, max_lines: int) -> str:
    return (f"{path} has more than {max_lines} lines; read whole it stays in context for every later turn. "
            "Read selectively: Grep first, then Read with offset/limit (or sed -n / head), or hand the question "
            "to an Explore subagent. Only if the owner explicitly asks for the whole file: "
            f"{READ_OVERRIDE}=1.")


def read_brake(data: dict, profile) -> Optional[str]:
    if os.environ.get(READ_OVERRIDE) == "1":
        return None
    if not is_read_only_role(data.get("agent_type"), profile.read_only_roles):
        return None
    cwd = Path(data.get("cwd") or os.getcwd())
    tool, tin = data.get("tool_name"), data.get("tool_input") or {}
    max_lines = profile.read_max_lines
    if tool == "Read":
        candidates = [p for p in [whole_read_path(tin)] if p]
        base = cwd
    elif tool == "Bash":
        command = tin.get("command") or ""
        if f"{READ_OVERRIDE}=1" in command:
            return None
        candidates = cat_targets(command)
        prefix = cd_prefix(command)
        base = (cwd / prefix) if prefix else cwd
    else:
        return None
    for c in candidates:
        p = Path(c).expanduser()
        p = p if p.is_absolute() else base / p
        if p.is_file() and exceeds_lines(p, max_lines):
            return full_read_reason(c, max_lines)
    return None


# ---------------------------------------------------------------- entry

_UNSET: Any = object()


def evaluate(data: dict, profile: Any = _UNSET) -> Optional[dict]:
    """Decision JSON for one hook input, or None to allow. `profile` may be injected (tests; None = no profile)."""
    if data.get("hook_event_name", "PreToolUse") != "PreToolUse":
        return None
    tool, tin = data.get("tool_name"), data.get("tool_input") or {}
    if tool not in ("Bash", "Read"):
        return None
    cwd = Path(data.get("cwd") or os.getcwd())
    command = str(tin.get("command") or "") if tool == "Bash" else ""
    if command:
        reason = command_rule(command)
        if reason:
            return deny(reason)
    pushes = bool(command) and bool(push_dirs(command, cwd))
    api = bool(command) and api_writes(command)
    if profile is _UNSET:
        profile = load_profile(str(cwd)) if (pushes or api or data.get("agent_type")) else None
    if pushes:
        max_rounds = int(profile.data["review"]["max_rounds"]) if profile is not None else DEFAULT_MAX_ROUNDS
        reason = bot_round_reason(command, cwd, max_rounds)
        if reason:
            return deny(reason)
    if profile is not None:
        reason = read_brake(data, profile)
        if reason:
            return deny(reason)
    gate = None
    try:
        gate = push_gate(command, cwd, data.get("agent_type")) if command else None
    except Exception as e:  # fail open, but say so
        print(f"agent-hq guard: push gate skipped ({e})", file=sys.stderr)
    if gate and "hookSpecificOutput" in gate:
        return gate
    if api:
        allow = list(profile.data["external_effects"].get("api_allow") or []) if profile is not None else []
        reason = api_ask_reason(command, allow)
        if reason:
            return ask(reason)
    return gate


def without_ask(out: Optional[dict], command: str) -> Optional[dict]:
    """The decision for a harness whose hooks know no "ask"."""
    d = (out or {}).get("hookSpecificOutput") or {}
    if d.get("permissionDecision") != "ask":
        return out
    if os.environ.get(API_OVERRIDE) == "1" or f"{API_OVERRIDE}=1" in command:
        return None
    return {"hookSpecificOutput": {**d, "permissionDecision": "deny", "permissionDecisionReason": (
        f"{d['permissionDecisionReason']} Show the owner the content and ask; after their yes repeat it with {API_OVERRIDE}=1.")}}


def main() -> int:
    try:
        data = json.loads(sys.stdin.read() or "{}")
        if not isinstance(data, dict):
            return 0
        out = evaluate(data)
        if "--harness" in sys.argv:
            out = without_ask(out, str((data.get("tool_input") or {}).get("command") or ""))
    except Exception as e:  # fail open
        print(f"agent-hq guard: internal error, allowing ({e})", file=sys.stderr)
        return 0
    if out:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
