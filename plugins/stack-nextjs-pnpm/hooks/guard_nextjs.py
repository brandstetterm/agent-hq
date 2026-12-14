#!/usr/bin/env python3
"""stack-nextjs-pnpm guard — a PreToolUse command hook (matcher `Bash`). Python ≥ 3.9 stdlib.

Blocks runs that touch the whole repo, and points to the scoped command instead:
  - `pnpm test` / `pnpm coverage` (also `pnpm run …`, `npm …`, `yarn …`) without a path or filter argument
  - `pnpm format` and `prettier --write .`
  - argument-less `vitest` / `vitest run` (via `pnpm exec`, `pnpm`, `npx` or bare)
  - Vitest or test-script runs on whole test directories: `.`, `src`, `tests`, `tests/unit`,
    `tests/unit/<area>`, `tests/integration[/<area>]`, `tests/e2e`
Allowed: `pnpm exec vitest related --run <files>`, `pnpm exec vitest run <test files>`, `prettier --write <files>`.
Override: AGENT_HQ_ALLOW_FULL_SUITE=1 in the session env or written into the command (only on the owner's
explicit request).

Scope: acts only when the folder the command runs in (hook `cwd`, adjusted by a leading `cd <dir> &&` or
`pnpm -C <dir>`) lies inside a [[repos]] entry with stack = "nextjs-pnpm" of the agent-hq profile
(`.agent-hq/profile.toml`, found via env AGENT_HQ_PROFILE or upwards from cwd / CLAUDE_PROJECT_DIR). Without a
profile it acts when that folder (or a parent up to the git root) has a pnpm-lock.yaml.

Hook input/output per https://code.claude.com/docs/en/hooks.md: stdin JSON with cwd, tool_name, tool_input.command;
deny = JSON {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
"permissionDecisionReason": …}} on stdout with exit 0. Fails open on any error.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Optional

OVERRIDE = "AGENT_HQ_ALLOW_FULL_SUITE"
STACK = "nextjs-pnpm"
WRAPPERS = {"sudo", "env", "command", "exec", "nohup", "time", "nice", "xargs", "!"}
REDIRECT_OPS = {">", ">>", "<", "2>", "2>>", "&>", ">&", "1>"}
PKG_MANAGERS = {"pnpm", "npm", "yarn"}
PM_DIR_FLAGS = {"-C", "--dir", "--prefix", "--cwd"}
VITEST_VALUE_FLAGS = {"-t", "--testNamePattern", "--project", "-c", "--config", "--reporter", "--environment",
                      "--pool", "--shard", "--mode", "--outputFile", "--maxWorkers", "--minWorkers"}
VITEST_DIR_FLAGS = {"--dir", "--root", "-r"}
BROAD_ROOTS = {"", ".", "src", "app", "tests", "test", "__tests__"}
BROAD_DIR = re.compile(r"^(?:tests?|__tests__)/(?:unit|integration|e2e)(?:/[^/]+)?$")

SCOPED_HINT = ("Run only what your change touches: pnpm exec vitest related --run <changed source files> "
               "(plus pnpm exec vitest run <test files you changed>).")
OVERRIDE_HINT = f"A full run only on the owner's explicit request: {OVERRIDE}=1."


# ---------------------------------------------------------------- shell parsing (same rules as agent-hq guard)

def strip_heredocs(cmd: str) -> str:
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
    """Quoted args keep their content (paths may be quoted) but lose their power to split commands."""
    def keep(m: "re.Match[str]") -> str:
        inner = m.group(0)[1:-1]
        return inner if re.fullmatch(r"[\w./@:=*-]+", inner) else "__quoted__"
    return re.sub(r"'[^']*'|\"(?:\\.|[^\"\\])*\"", keep, cmd)


def command_segments(command: str) -> list:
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


# ---------------------------------------------------------------- rules

def is_broad(arg: str) -> bool:
    p = re.sub(r"^\./", "", arg).rstrip("/")
    if re.search(r"\.[cm]?[jt]sx?$", p):
        return False
    return p in BROAD_ROOTS or bool(BROAD_DIR.match(p))


def pm_split(words: list) -> tuple:
    """(dir, rest) for a package-manager command: strips `-C <dir>` / `--dir <dir>` and similar."""
    rest, d, i = [], None, 1
    while i < len(words):
        w = words[i]
        if w in PM_DIR_FLAGS and i + 1 < len(words):
            d = words[i + 1]
            i += 2
            continue
        m = re.match(r"^(?:--dir|--prefix|--cwd)=(.+)$", w)
        if m:
            d = m.group(1)
        else:
            rest.append(w)
        i += 1
    return d, rest


def vitest_args(words: list) -> Optional[list]:
    """Arguments after `vitest` when the segment runs Vitest, else None."""
    head = os.path.basename(words[0])
    if head == "vitest":
        return words[1:]
    if head in ("npx", "bunx"):
        rest = [w for w in words[1:] if not w.startswith("-")]
        return words[words.index("vitest") + 1:] if rest[:1] == ["vitest"] else None
    if head in PKG_MANAGERS:
        _, rest = pm_split(words)
        if rest[:2] in (["exec", "vitest"], ["dlx", "vitest"]):
            return rest[2:]
        if rest[:1] == ["vitest"]:
            return rest[1:]
    return None


def vitest_verdict(args: list) -> Optional[str]:
    args = [a for a in args if a != "--"]
    mode = args[0] if args and not args[0].startswith("-") and args[0] in ("run", "watch", "related", "dev") else None
    if mode:
        args = args[1:]
    paths, i = [], 0
    while i < len(args):
        a = args[i]
        if a in VITEST_VALUE_FLAGS:
            i += 2
            continue
        if a in VITEST_DIR_FLAGS and i + 1 < len(args):
            paths.append(args[i + 1])
            i += 2
            continue
        m = re.match(r"^(?:--dir|--root)=(.+)$", a)
        if m:
            paths.append(m.group(1))
        elif not a.startswith("-"):
            paths.append(a)
        i += 1
    broad = [p for p in paths if is_broad(p)]
    if broad:
        return (f"vitest on {broad[0]} runs a whole test directory (hundreds of suites). {SCOPED_HINT} "
                f"{OVERRIDE_HINT}")
    if not paths:
        what = f"vitest {mode}".strip() if mode else "vitest"
        return f"'{what}' without file arguments runs the full suite. {SCOPED_HINT} {OVERRIDE_HINT}"
    return None


def script_verdict(words: list) -> Optional[str]:
    head = os.path.basename(words[0])
    if head not in PKG_MANAGERS:
        return None
    _, rest = pm_split(words)
    rest = [w for w in rest if w not in ("--silent", "-s", "--if-present")]
    if rest[:1] == ["run"]:
        rest = rest[1:]
    if not rest:
        return None
    script, args = rest[0], [a for a in rest[1:] if a != "--"]
    if script == "format":
        return ("repo-wide formatting is blocked: it rewrites files you did not touch. "
                "Format only your own files: pnpm exec prettier --write <files>.")
    if script in ("test", "coverage"):
        paths = [a for a in args if not a.startswith("-")]
        broad = [p for p in paths if is_broad(p)]
        if broad:
            return (f"{head} {script} on {broad[0]} runs a whole test directory. {SCOPED_HINT} {OVERRIDE_HINT}")
        if not paths:
            return (f"'{head} {script}' runs the full suite of the repo. {SCOPED_HINT} "
                    "For coverage of your change add --coverage --coverage.include=<source files>. "
                    f"{OVERRIDE_HINT}")
    return None


def prettier_verdict(words: list) -> Optional[str]:
    if "prettier" not in [os.path.basename(w) for w in words[:3]]:
        return None
    if ("--write" in words or "-w" in words) and any(w in (".", "./") for w in words):
        return ("prettier --write . is blocked: it rewrites files you did not touch. "
                "Format only your own files: pnpm exec prettier --write <files>.")
    return None


def segment_dirs(command: str, cwd: Path) -> list:
    """(words, folder the segment runs in) for each simple command, following `cd <dir> &&` and `pnpm -C <dir>`."""
    out, base = [], cwd
    for words in command_segments(command):
        if words[0] == "cd" and len(words) > 1:
            base = base / os.path.expanduser(words[1])
            continue
        d = base
        if os.path.basename(words[0]) in PKG_MANAGERS:
            pm_dir, _ = pm_split(words)
            if pm_dir:
                d = base / os.path.expanduser(pm_dir)
        out.append((words, d))
    return out


def classify(words: list) -> Optional[str]:
    reason = script_verdict(words) or prettier_verdict(words)
    if reason:
        return reason
    args = vitest_args(words)
    return vitest_verdict(args) if args is not None else None


# ---------------------------------------------------------------- scope: is this a nextjs-pnpm repo?

def find_profile(cwd: Path) -> Optional[Path]:
    env = os.environ.get("AGENT_HQ_PROFILE")
    if env:
        p = Path(env).expanduser()
        return p if p.is_file() else None
    for start in [cwd] + ([Path(os.environ["CLAUDE_PROJECT_DIR"])] if os.environ.get("CLAUDE_PROJECT_DIR") else []):
        start = start.resolve()
        for d in [start, *start.parents]:
            cand = d / ".agent-hq" / "profile.toml"
            if cand.is_file():
                return cand
    return None


def profile_repos(path: Path) -> list:
    """[(path, stack)] of the profile's [[repos]]: tomllib/tomli when available, else a line scan of [[repos]]."""
    text = path.read_text(encoding="utf-8")
    try:
        try:
            import tomllib as toml  # type: ignore[import-not-found]
        except ModuleNotFoundError:
            import tomli as toml  # type: ignore[import-not-found,no-redef]
        return [(r.get("path", ""), r.get("stack", "other")) for r in toml.loads(text).get("repos", [])
                if isinstance(r, dict)]
    except ModuleNotFoundError:
        pass
    repos, cur = [], None
    for line in text.splitlines():
        s = line.split("#", 1)[0].strip()
        if s.startswith("[["):
            cur = {} if s.replace(" ", "") == "[[repos]]" else None
            if cur is not None:
                repos.append(cur)
            continue
        if s.startswith("["):
            cur = None
            continue
        m = re.match(r"^(path|stack)\s*=\s*([\"'])(.*?)\2\s*$", s)
        if cur is not None and m:
            cur[m.group(1)] = m.group(3)
    return [(r.get("path", ""), r.get("stack", "other")) for r in repos]


def in_scope(folder: Path, profile: Optional[Path]) -> bool:
    folder = folder.resolve()
    if profile is not None:
        root = profile.parent.parent if profile.parent.name == ".agent-hq" else profile.parent
        for rel, stack in profile_repos(profile):
            if stack != STACK or not rel:
                continue
            rp = Path(rel).expanduser()
            rp = (rp if rp.is_absolute() else root / rp).resolve()
            if folder == rp or rp in folder.parents:
                return True
        return False
    for d in [folder, *folder.parents]:
        if (d / "pnpm-lock.yaml").is_file():
            return True
        if (d / ".git").exists():
            return False
    return False


# ---------------------------------------------------------------- entry

def evaluate(data: dict, profile: Any = "discover") -> Optional[dict]:
    """Decision JSON or None. `profile`: "discover" (default), a Path, or None (no profile)."""
    if data.get("tool_name") != "Bash" or data.get("hook_event_name", "PreToolUse") != "PreToolUse":
        return None
    command = str((data.get("tool_input") or {}).get("command") or "")
    if not command or os.environ.get(OVERRIDE) == "1" or f"{OVERRIDE}=1" in command:
        return None
    cwd = Path(data.get("cwd") or os.getcwd())
    hits = [(classify(words), d) for words, d in segment_dirs(command, cwd)]
    hits = [(r, d) for r, d in hits if r]
    if not hits:
        return None
    if profile == "discover":
        profile = find_profile(cwd)
    for reason, d in hits:
        if in_scope(d, profile):
            return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                           "permissionDecisionReason": f"stack-nextjs-pnpm guard: {reason}"}}
    return None


def main() -> int:
    try:
        data = json.loads(sys.stdin.read() or "{}")
        out = evaluate(data) if isinstance(data, dict) else None
    except Exception as e:  # fail open
        print(f"stack-nextjs-pnpm guard: internal error, allowing ({e})", file=sys.stderr)
        return 0
    if out:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
