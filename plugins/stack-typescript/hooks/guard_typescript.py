#!/usr/bin/env python3
"""stack-typescript guard — a PreToolUse command hook (matcher `Bash`). Python >= 3.9 stdlib.

Blocks runs that touch the whole repo, and points to the scoped command instead:
  - test/coverage scripts without a file argument: `<pm> test`, `<pm> run test`, `<pm> coverage`,
    `<pm> run test:unit`, `npm t`, `bun test` (pm = pnpm, npm, yarn, bun)
  - repo-wide formatting: the `format` script, `prettier --write .`, `biome format|check|lint --write` on `.` or
    without files, `eslint --fix .`
  - argument-less Vitest or Jest (`vitest`, `vitest run`, `vitest related --run`, `jest`, `jest --coverage`), bare
    or via `pnpm exec`, `pnpm dlx`, `npx`, `npm exec`, `yarn`, `yarn dlx`, `bunx`, `bun x`
  - Vitest/Jest/test-script runs on whole test directories: `.`, `src`, `app`, `tests`, `tests/unit`,
    `tests/unit/<area>`, `tests/integration[/<area>]`, `tests/e2e`
Allowed: `vitest related --run <files>`, `vitest run <test files>`, `jest --findRelatedTests <files>`,
`jest <test files>`, `--changed` / `--onlyChanged` / `--changedSince`, `prettier --write <files>`.
Override: AGENT_HQ_ALLOW_FULL_SUITE=1 in the session env or written into the command (only on the owner's
explicit request).

Scope: acts only when the folder the command runs in (hook `cwd`, adjusted by a leading `cd <dir> &&` or a package
manager's `-C/--dir/--prefix/--cwd <dir>`) lies inside a [[repos]] entry of the agent-hq profile whose `stack`
contains typescript, react or nextjs (or the legacy nextjs-pnpm), or whose `stack_skill` names one of the
stack-typescript / stack-react / stack-nextjs skills. The profile is `.agent-hq/profile.toml`, found via env
AGENT_HQ_PROFILE or upwards from cwd / CLAUDE_PROJECT_DIR. Without a profile it acts when that folder (or a parent
up to the git root) has a JavaScript lockfile (pnpm-lock.yaml, package-lock.json, yarn.lock, bun.lock, bun.lockb).

Hook input/output per https://code.claude.com/docs/en/hooks.md: stdin JSON with cwd, tool_name, tool_input.command;
deny = JSON {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
"permissionDecisionReason": ...}} on stdout with exit 0. Fails open on any error.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Optional

NAME = "stack-typescript guard"
OVERRIDE = "AGENT_HQ_ALLOW_FULL_SUITE"
STACKS = {"typescript", "react", "nextjs", "nextjs-pnpm"}
SKILL_PLUGINS = {"stack-typescript", "stack-react", "stack-nextjs", "stack-nextjs-pnpm"}
LOCKFILES = ("pnpm-lock.yaml", "package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "bun.lock", "bun.lockb")

WRAPPERS = {"sudo", "env", "command", "exec", "nohup", "time", "nice", "xargs", "!"}
REDIRECT_OPS = {">", ">>", "<", "2>", "2>>", "&>", ">&", "1>"}
PKG_MANAGERS = {"pnpm", "npm", "yarn", "bun"}
PM_DIR_FLAGS = {"-C", "--dir", "--prefix", "--cwd"}
EXEC_PREFIX = {"pnpm": "pnpm exec", "npm": "npx", "yarn": "yarn", "bun": "bunx"}
RUNNERS = ("vitest", "jest")
TEST_SCRIPTS = {"test", "coverage", "test:unit", "test:coverage"}
# runner flags that take a value (the value is no path)
VALUE_FLAGS = {"-t", "--testNamePattern", "--project", "-c", "--config", "--reporter", "--reporters", "--environment",
               "--env", "--testEnvironment", "--pool", "--shard", "--mode", "--outputFile", "--maxWorkers", "-w",
               "--minWorkers", "--selectProjects", "--collectCoverageFrom", "--coverageReporters", "--seed"}
# flags whose value is a folder or path pattern (counted as a path argument)
PATH_FLAGS = {"--dir", "--root", "-r", "--rootDir", "--roots", "--testPathPattern", "--testPathPatterns"}
# flags that scope a run to changed files by themselves
CHANGED_FLAGS = {"--changed", "--onlyChanged", "-o", "--changedSince", "--lastCommit"}
BROAD_ROOTS = {"", ".", "src", "app", "lib", "tests", "test", "__tests__"}
BROAD_DIR = re.compile(r"^(?:tests?|__tests__)/(?:unit|integration|e2e)(?:/[^/]+)?$")

OVERRIDE_HINT = f"A full run only on the owner's explicit request: {OVERRIDE}=1."


def scoped_hint(head: str) -> str:
    x = EXEC_PREFIX.get(head, "npx")
    return (f"Run only what your change touches: {x} vitest related --run <changed source files> or "
            f"{x} jest --findRelatedTests <changed source files> (whichever the repo uses), plus the test files "
            "you changed.")


def format_hint(head: str) -> str:
    x = EXEC_PREFIX.get(head, "npx")
    return f"Format only your own files: {x} prettier --write <files> (or {x} biome format --write <files>)."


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
    """(dir, rest) for a package-manager command: strips `-C <dir>` / `--dir <dir>` / `--prefix` / `--cwd`."""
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


def runner_args(words: list) -> Optional[tuple]:
    """(runner, args after the runner) when the segment runs Vitest or Jest, else None."""
    head = os.path.basename(words[0])
    if head in RUNNERS:
        return head, words[1:]
    if head in ("npx", "bunx"):
        rest = [w for w in words[1:] if not w.startswith("-")]
        if rest[:1] and rest[0] in RUNNERS:
            return rest[0], words[words.index(rest[0]) + 1:]
        return None
    if head in PKG_MANAGERS:
        _, rest = pm_split(words)
        if rest[:1] and rest[0] in ("exec", "dlx", "x") and len(rest) > 1:
            tail = [w for w in rest[1:] if w != "--"]
            if tail[:1] and tail[0] in RUNNERS:
                return tail[0], tail[1:]
            return None
        if rest[:1] and rest[0] in RUNNERS:
            return rest[0], rest[1:]
    return None


def path_args(args: list) -> tuple:
    """(paths, scoped_by_changed_flag) from runner or script arguments."""
    paths, changed, i = [], False, 0
    while i < len(args):
        a = args[i]
        if a == "--":
            i += 1
            continue
        flag = a.split("=", 1)[0]
        if flag in CHANGED_FLAGS:
            changed = True
            i += 1 if "=" in a or flag != "--changedSince" else 2
            continue
        if a in VALUE_FLAGS:
            i += 2
            continue
        if a in PATH_FLAGS and i + 1 < len(args):
            paths.append(args[i + 1])
            i += 2
            continue
        if flag in PATH_FLAGS and "=" in a:
            paths.append(a.split("=", 1)[1])
        elif not a.startswith("-"):
            paths.append(a)
        i += 1
    return paths, changed


def runner_verdict(runner: str, args: list, head: str) -> Optional[str]:
    args = [a for a in args if a != "--"]
    mode = None
    if runner == "vitest" and args and args[0] in ("run", "watch", "related", "dev"):
        mode, args = args[0], args[1:]
    paths, changed = path_args(args)
    broad = [p for p in paths if is_broad(p)]
    if broad:
        return (f"{runner} on {broad[0]} runs a whole test directory (hundreds of suites). {scoped_hint(head)} "
                f"{OVERRIDE_HINT}")
    if not paths and not changed:
        what = f"{runner} {mode}" if mode else runner
        return f"'{what}' without file arguments runs the full suite. {scoped_hint(head)} {OVERRIDE_HINT}"
    return None


def script_verdict(words: list) -> Optional[str]:
    head = os.path.basename(words[0])
    if head not in PKG_MANAGERS:
        return None
    _, rest = pm_split(words)
    rest = [w for w in rest if w not in ("--silent", "-s", "--if-present")]
    if rest[:1] and rest[0] in ("run", "run-script"):
        rest = rest[1:]
    if not rest:
        return None
    script, args = rest[0], rest[1:]
    if script == "t" and head == "npm":
        script = "test"
    if script == "format":
        return f"repo-wide formatting is blocked: it rewrites files you did not touch. {format_hint(head)}"
    if script in TEST_SCRIPTS:
        paths, changed = path_args(args)
        broad = [p for p in paths if is_broad(p)]
        if broad:
            return f"{head} {script} on {broad[0]} runs a whole test directory. {scoped_hint(head)} {OVERRIDE_HINT}"
        if not paths and not changed:
            return (f"'{head} {script}' runs the full suite of the repo. {scoped_hint(head)} "
                    "For coverage of your change add --coverage limited to your source files. "
                    f"{OVERRIDE_HINT}")
    return None


def _tool_index(words: list, tool: str) -> Optional[int]:
    """Index of `tool` when the segment runs it (bare, or launched by a package manager / npx / bunx)."""
    if os.path.basename(words[0]) == tool:
        return 0
    if os.path.basename(words[0]) not in PKG_MANAGERS | {"npx", "bunx"}:
        return None
    for i, w in enumerate(words[1:5], 1):
        if os.path.basename(w) == tool:
            return i
    return None


def formatter_verdict(words: list) -> Optional[str]:
    head = os.path.basename(words[0])
    i = _tool_index(words, "prettier")
    if i is not None:
        rest = words[i + 1:]
        if "--write" in rest or "-w" in rest:
            paths = [w for w in rest if not w.startswith("-")]
            if not paths or any(is_broad(p) for p in paths):
                return f"prettier --write on the whole repo is blocked: it rewrites files you did not touch. " \
                       f"{format_hint(head)}"
        return None
    i = _tool_index(words, "biome")
    if i is not None:
        rest = words[i + 1:]
        sub = rest[0] if rest else ""
        writes = any(w in ("--write", "--apply", "--apply-unsafe", "--fix") for w in rest)
        if sub in ("format", "check", "lint") and writes:
            paths = [w for w in rest[1:] if not w.startswith("-")]
            if not paths or any(is_broad(p) for p in paths):
                return f"biome {sub} --write on the whole repo is blocked: it rewrites files you did not touch. " \
                       f"{format_hint(head)}"
        return None
    i = _tool_index(words, "eslint")
    if i is not None:
        rest = words[i + 1:]
        if "--fix" in rest:
            paths = [w for w in rest if not w.startswith("-")]
            if not paths or any(is_broad(p) for p in paths):
                return ("eslint --fix on the whole repo is blocked: it rewrites files you did not touch. "
                        f"Fix only your own files: {EXEC_PREFIX.get(head, 'npx')} eslint --fix <files>.")
    return None


def segment_dirs(command: str, cwd: Path) -> list:
    """(words, folder the segment runs in) per simple command, following `cd <dir> &&` and `<pm> -C <dir>`."""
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
    reason = formatter_verdict(words)
    if reason:
        return reason
    run = runner_args(words)
    if run is not None:
        return runner_verdict(run[0], run[1], os.path.basename(words[0]))
    return script_verdict(words)


# ---------------------------------------------------------------- scope: is this a TypeScript repo?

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


def _as_list(v: Any) -> list:
    if v is None:
        return []
    return [v] if isinstance(v, str) else [x for x in v if isinstance(x, str)]


def profile_repos(path: Path) -> list:
    """[(path, [stacks], [stack skills])] of the profile's [[repos]]: tomllib/tomli when available, else a line
    scan of [[repos]] (string or one-line string-array values)."""
    text = path.read_text(encoding="utf-8")
    try:
        try:
            import tomllib as toml  # type: ignore[import-not-found]
        except ModuleNotFoundError:
            import tomli as toml  # type: ignore[import-not-found,no-redef]
        return [(r.get("path", ""), _as_list(r.get("stack")), _as_list(r.get("stack_skill")))
                for r in toml.loads(text).get("repos", []) if isinstance(r, dict)]
    except ModuleNotFoundError:
        pass
    repos, cur = [], None
    for line in text.splitlines():
        s = re.sub(r"#[^\"']*$", "", line).strip()
        if s.startswith("[["):
            cur = {} if s.replace(" ", "") == "[[repos]]" else None
            if cur is not None:
                repos.append(cur)
            continue
        if s.startswith("["):
            cur = None
            continue
        m = re.match(r"^(path|stack|stack_skill)\s*=\s*(.+)$", s)
        if cur is not None and m:
            cur[m.group(1)] = [q[1] for q in re.findall(r"([\"'])(.*?)\1", m.group(2))]
    return [((r.get("path") or [""])[0], r.get("stack", []), r.get("stack_skill", [])) for r in repos]


def repo_matches(stacks: list, skills: list) -> bool:
    if any(s in STACKS for s in stacks):
        return True
    return any(sk.split(":", 1)[0] in SKILL_PLUGINS for sk in skills)


def in_scope(folder: Path, profile: Optional[Path]) -> bool:
    folder = folder.resolve()
    if profile is not None:
        root = profile.parent.parent if profile.parent.name == ".agent-hq" else profile.parent
        for rel, stacks, skills in profile_repos(profile):
            if not rel or not repo_matches(stacks, skills):
                continue
            rp = Path(rel).expanduser()
            rp = (rp if rp.is_absolute() else root / rp).resolve()
            if folder == rp or rp in folder.parents:
                return True
        return False
    for d in [folder, *folder.parents]:
        if any((d / f).is_file() for f in LOCKFILES):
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
                                           "permissionDecisionReason": f"{NAME}: {reason}"}}
    return None


def main() -> int:
    try:
        data = json.loads(sys.stdin.read() or "{}")
        out = evaluate(data) if isinstance(data, dict) else None
    except Exception as e:  # fail open
        print(f"{NAME}: internal error, allowing ({e})", file=sys.stderr)
        return 0
    if out:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
