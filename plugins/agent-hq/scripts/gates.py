#!/usr/bin/env python3
"""gates.py — runs the project's gates and records the result for a commit. Python >= 3.9, standard library only.

The gates are the [[gates]] of .agent-hq/profile.toml. `run` writes a record into the worktree's git dir; the guard
hook lets `git push` / `gh pr create` pass only when that record is green for HEAD (profile [loop] enforce).

  gates.py run    [--wt DIR] [--base REF] [--handoff]   run the gates, write the record, exit 1 when red
  gates.py run    --only NAME [--wt DIR] [--base REF]   try one gate; writes no record
  gates.py check  [--wt DIR] [--handoff]                exit 0 when the record allows a push of HEAD
  gates.py show   [--wt DIR]                            print the record
  gates.py list   [--wt DIR]                            the gates that apply to this checkout
  gates.py detect [--repo KEY]                          propose [[gates]] from the repos' manifests; writes nothing

A gate is a command: exit code 0 passes. It runs in the repo's folder of the worktree. Placeholders in `run`:
  {changed} changed files that match `files`, relative to that folder · {base} merge base · {wt} worktree ·
  {project} the folder that contains .agent-hq/
An output line `::gate <text>` becomes the short result ("87 % (27/31)").
Exit codes of `run`: 0 green, 1 red, 2 could not run (uncommitted changes, unknown base, no or broken profile).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Optional


def _load_profile_module() -> Any:
    if "agent_hq_profile" in sys.modules:
        return sys.modules["agent_hq_profile"]
    spec = importlib.util.spec_from_file_location("agent_hq_profile", Path(__file__).resolve().parent / "profile.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["agent_hq_profile"] = mod
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


P = _load_profile_module()
RECORD = "agent-hq-gates.json"
TAIL = 60  # lines of output kept per red gate


class GateError(Exception):
    """The gates cannot run or be judged."""


# ---------------------------------------------------------------- git

def git(wt: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(wt), *args], capture_output=True, text=True)
    if r.returncode:
        raise GateError(f"git {args[0]}: {(r.stderr.strip().splitlines() or ['failed'])[-1]}")
    return r.stdout.strip()


def toplevel(path: Path) -> Path:
    return Path(git(path, "rev-parse", "--show-toplevel"))


def record_path(wt: Path) -> Path:
    return Path(wt, git(wt, "rev-parse", "--git-dir")) / RECORD


def is_clean(wt: Path) -> bool:
    return not git(wt, "status", "--porcelain", "--untracked-files=no")


def changed_files(wt: Path, base: str) -> list[str]:
    """Files added or changed since the merge base, without deleted ones."""
    out = git(wt, "-c", "core.quotePath=false", "diff", "--name-only", "--diff-filter=ACMR",
              f"{git(wt, 'merge-base', base, 'HEAD')}..HEAD")
    return [p for p in out.splitlines() if (wt / p).exists()]


def default_base(wt: Path, repo: dict) -> str:
    remote = f"{repo.get('remote') or 'origin'}/{repo['base']}"
    r = subprocess.run(["git", "-C", str(wt), "rev-parse", "--verify", "--quiet", remote], capture_output=True)
    return remote if r.returncode == 0 else repo["base"]


def profile_for(wt: Path) -> Any:
    """The profile that governs a worktree, or None."""
    try:
        return P.Profile.for_checkout(wt)
    except P.ProfileError as e:
        raise GateError(str(e)) from e


# ---------------------------------------------------------------- which gates apply

def glob_re(pattern: str) -> re.Pattern:
    """`**/` any folders, `*` and `?` within one, `{a,b}` either."""
    out, depth = "", 0
    for t in re.findall(r"\*\*/|\*\*|.", pattern):
        if t == "{":
            out, depth = out + "(?:", depth + 1
        elif t == "}" and depth:
            out, depth = out + ")", depth - 1
        else:
            out += {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]",
                    ",": "|" if depth else ","}.get(t, re.escape(t))
    return re.compile(out + r"\Z")


def matching(files: list[str], patterns: list[str]) -> list[str]:
    yes = [glob_re(p) for p in patterns if not p.startswith("!")] or [glob_re("**")]
    no = [glob_re(p[1:]) for p in patterns if p.startswith("!")]
    return [f for f in files if any(p.match(f) for p in yes) and not any(p.match(f) for p in no)]


def jobs_for(prof: Any, wt: Path, files: Optional[list[str]], handoff: bool) -> list[dict]:
    """The gates to run for these changed files: {name, gate, dir, files}. Each file belongs to the deepest repo entry
    that holds it; only entries with changed files get gates (`files` None: all entries). Where several entries share
    a checkout, the name carries the repo key (`lint:web`)."""
    entries = prof.checkout_repos(wt)
    own: dict[str, list[str]] = {r["key"]: [] for r, _ in entries}
    deepest_first = sorted(entries, key=lambda e: -len(e[1]))
    for f in files or []:
        for r, sub in deepest_first:
            if not sub or f.startswith(sub + "/"):
                own[r["key"]].append(f[len(sub) + 1:] if sub else f)
                break
    out = []
    for r, sub in entries:
        if files is not None and not own[r["key"]]:
            continue
        for g in prof.data["gates"]:
            if g["repo"] in ("", r["key"]) and (g["when"] == "wp" or handoff):
                out.append({"name": f"{g['name']}:{r['key']}" if len(entries) > 1 else g["name"], "gate": g,
                            "dir": wt / sub, "files": matching(own[r["key"]], g["files"])})
    return out


# ---------------------------------------------------------------- running

def run_job(job: dict, wt: Path, base: str, project: Path) -> dict:
    """One gate → its result: `status` pass, fail, or warn for a red gate that only reports."""
    gate, hits, began = job["gate"], job["files"], time.time()
    res = {"gate": job["name"], "pass": True, "status": "pass", "when": gate["when"], "mode": gate["mode"],
           "note": "", "tail": "", "seconds": 0.0}
    if not hits and (gate["files"] or "{changed}" in gate["run"]):
        return {**res, "note": "no matching files"}
    fill = {"changed": " ".join(shlex.quote(f if not f.startswith("-") else f"./{f}") for f in hits),
            "base": git(wt, "merge-base", base, "HEAD"),
            "wt": shlex.quote(str(wt)), "project": shlex.quote(str(project))}
    cmd = re.sub(r"\{(changed|base|wt|project)\}", lambda m: fill[m[1]], gate["run"])
    proc = subprocess.Popen(["bash", "-c", cmd], cwd=str(job["dir"]), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, errors="replace", start_new_session=True)
    try:
        out, code = proc.communicate(timeout=gate["timeout"])[0], proc.returncode
    except subprocess.TimeoutExpired:
        _kill_group(proc)
        out, code = f"{proc.communicate()[0]}\n::gate timeout\nstopped after {gate['timeout']} s", 1
    except BaseException:  # interrupted: leave nothing running
        _kill_group(proc)
        raise
    lines = out.strip().splitlines()
    notes = [ln[7:].strip() for ln in lines if ln.startswith("::gate ")]
    res.update(note=notes[-1] if notes else "", seconds=round(time.time() - began, 1))
    if code:
        res.update({"status": "warn" if gate["mode"] == "report" else "fail", "pass": gate["mode"] == "report",
                    "tail": "\n".join([ln for ln in lines if not ln.startswith("::gate ")][-TAIL:])})
    return res


def _kill_group(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)  # with everything it started
    except ProcessLookupError:
        pass


def show_result(r: dict, on_fail: str = "") -> None:
    mark = {"pass": "✓", "fail": "✗", "warn": "!"}[r["status"]]
    extra = " — only reports, does not block: do not fix it because of this" if r["status"] == "warn" else ""
    print(f"{mark} {r['gate']}{' ' + r['note'] if r['note'] else ''} ({r['seconds']} s){extra}")
    if r["tail"]:
        print(r["tail"])
    if r["status"] == "fail":
        print(f"→ {r['gate']}: give this output to {on_fail or 'implementer'}")


def append_log(prof: Any, name: str, entry: dict) -> None:
    """One line in a .jsonl file of the state folder; a log that cannot be written never stops anything."""
    try:
        with prof.state_path(name).open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": stamp(), **entry}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def stamp() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def write_json(path: Path, doc: dict) -> None:
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


class Progress:
    """Live state of a run in <state>/gates/<worktree>.json, last run per kind. For display only: `verdict` reads the
    record, never this."""

    def __init__(self, prof: Any, wt: Path, head: str, handoff: bool, jobs: list[dict]):
        self.prof, self.wt, self.kind = prof, wt, "handoff" if handoff else "gates"
        self.run = {"head": head, "at": stamp(), "state": "running", "pid": os.getpid(),
                    "results": [{"gate": j["name"], "status": "pending", "when": j["gate"]["when"]} for j in jobs]}
        self.save()

    def set(self, i: int, status: str, **extra) -> None:
        self.run["results"][i].update(status=status, **extra)
        self.save()

    def done(self) -> None:
        self.run["state"] = "done"
        self.save()

    def save(self) -> None:
        try:
            path = self.prof.state_path("gates", f"{self.wt.name}.json")
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                doc = {"runs": {}}
            doc["wt"] = str(self.wt)
            doc["runs"][self.kind] = self.run
            write_json(path, doc)
        except OSError as e:
            print(f"gates: progress not written ({e})", file=sys.stderr)


def is_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        pass
    return True


def runs_of(prof: Any, name: str) -> list[dict]:
    """The last run per kind of the worktree called `name`, for display; `stale` when HEAD moved on since."""
    try:
        doc = json.loads((prof.state_dir / "gates" / f"{name}.json").read_text(encoding="utf-8"))
        wt, runs = Path(doc["wt"]), doc["runs"]
    except (OSError, ValueError, KeyError):
        return []
    try:
        head = git(wt, "rev-parse", "HEAD")
    except GateError:
        head = ""  # worktree removed
    out = []
    for kind, r in runs.items():
        state = "aborted" if r["state"] == "running" and not is_alive(r.get("pid", -1)) else r["state"]
        results = [{**x, "status": "pending"} if state == "aborted" and x["status"] == "running" else x
                   for x in r["results"]]
        out.append({"wt": name, "kind": kind, "head": r["head"], "at": r["at"], "state": state,
                    "stale": bool(head) and head != r["head"], "results": results})
    return out


# ---------------------------------------------------------------- the verdict

def verdict(wt: Path, need_handoff: bool, prof: Any = None) -> tuple[bool, str]:
    """(allowed, reason) for pushing HEAD of this worktree. Allowed when no gate applies."""
    prof = prof or profile_for(wt)
    if prof is None or not jobs_for(prof, wt, None, True):
        return True, "no [[gates]] for this repo"
    head = git(wt, "rev-parse", "HEAD")
    try:
        rec = json.loads(record_path(wt).read_text(encoding="utf-8"))
    except OSError:
        return False, "no gate record"
    except ValueError:
        return False, "gate record unreadable"
    if rec.get("head") != head:
        return False, f"gate record is for {str(rec.get('head'))[:9]}, HEAD is {head[:9]}"
    if not rec.get("pass"):
        red = ", ".join(r["gate"] for r in rec.get("results", []) if not r.get("pass"))
        return False, f"gates red for HEAD ({red})"
    if need_handoff and not rec.get("handoff"):
        return False, "the first push needs the handoff gates (--handoff)"
    ran = {r["gate"]: r.get("run") for r in rec.get("results", [])}
    now = jobs_for(prof, wt, changed_files(wt, rec["base"]), need_handoff)
    missing = [j["name"] for j in now if j["gate"]["mode"] == "block" and ran.get(j["name"]) != j["gate"]["run"]]
    if missing:
        return False, f"gate new or changed since the record: {', '.join(missing)}"
    return True, "gates green for HEAD"


# ---------------------------------------------------------------- git pre-push hook

PUSH_OVERRIDE = "AGENT_HQ_ALLOW_UNGATED_PUSH"
HOOK_MARK = "# agent-hq pre-push"
NO_SHA = re.compile(r"0+")


def pre_push(wt: Path, lines: list[str], prof: Any = None) -> tuple[int, str]:
    """(exit code, message) for git's pre-push lines `<local ref> <sha> <remote ref> <sha>`. Same rule as the guard of
    the harness, but git itself asks: it holds in every harness, in scripts and for people."""
    prof = prof or profile_for(wt)
    if prof is None or prof.enforce == "off" or os.environ.get(PUSH_OVERRIDE) == "1" or not jobs_for(prof, wt, None, True):
        return 0, ""
    base, head = prof.checkout_repos(wt)[0][0]["base"], git(wt, "rev-parse", "HEAD")
    for line in lines:
        parts = line.split()
        if len(parts) != 4 or NO_SHA.fullmatch(parts[1]) or not parts[2].startswith("refs/heads/"):
            continue
        branch, is_first = parts[2][len("refs/heads/"):], bool(NO_SHA.fullmatch(parts[3]))
        if branch == base:
            continue
        ok, why = verdict(wt, is_first, prof) if parts[1] == head else (False, "it is not HEAD here, push it from its own worktree")
        if ok:
            continue
        run = f"python3 {Path(__file__).resolve()} run --wt {shlex.quote(str(wt))}{' --handoff' if is_first else ''}"
        text = f"agent-hq push gate, {branch}: {why}. Run the gates: {run}"
        if prof.enforce == "warn":
            return 0, text
        return 1, f"{text}\nOnly with the owner's explicit okay: {PUSH_OVERRIDE}=1 git push …"
    return 0, ""


def cmd_pre_push(a) -> int:
    for k in [k for k in os.environ if k.startswith("GIT_")]:  # git points its hooks at one repository; we ask about several
        del os.environ[k]
    try:
        code, text = pre_push(toplevel(Path.cwd()), sys.stdin.read().splitlines())
    except Exception as e:  # fail open, like every guard of agent-hq
        code, text = 0, f"agent-hq push gate skipped ({e})"
    if text:
        print(text, file=sys.stderr)
    return code


def hook_state(repo: Path) -> tuple[str, Path]:
    """(ours | missing | foreign, file) of the pre-push hook in this checkout. Foreign also means a hooks folder set by
    core.hooksPath (husky and the like): it belongs to the project."""
    p = Path(git(repo, "rev-parse", "--git-path", "hooks/pre-push"))
    p = p if p.is_absolute() else repo / p
    if p.is_file():
        return ("ours" if HOOK_MARK in p.read_text(encoding="utf-8", errors="replace") else "foreign"), p
    return ("foreign" if git(repo, "config", "--default", "", "--get", "core.hooksPath") else "missing"), p


def hook_line() -> str:
    return f"python3 {shlex.quote(str(Path(__file__).resolve()))} pre-push"


def cmd_hook(a) -> int:
    repo = toplevel(Path(a.wt))
    state, p = hook_state(repo)
    if a.remove:
        if state == "ours":
            p.unlink()
        print(f"{p}: {'removed' if state == 'ours' else 'not ours, nothing removed'}")
        return 0
    if state == "foreign":
        print(f"{p}: the project has its own git hooks, nothing changed. Add this line to its pre-push hook yourself, "
              f"before anything that reads stdin:\n  {hook_line()} || exit 1")
        return 1
    script = shlex.quote(str(Path(__file__).resolve()))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"#!/bin/sh\n{HOOK_MARK}: gates.py hook --remove takes it away\n"
                 f"[ -f {script} ] || {{ echo 'agent-hq push gate skipped: {Path(__file__).name} is gone' >&2; exit 0; }}\n"
                 f"exec {hook_line()}\n", encoding="utf-8")
    p.chmod(0o755)
    print(f"{p}: installed, for every worktree of this repository")
    return 0


# ---------------------------------------------------------------- detect

JS = "**/*.{ts,tsx,mts,cts,js,jsx,mjs,cjs}"


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def _first(dirs: list[Path], names: dict[str, str], default: str) -> str:
    return next((v for d in dirs for n, v in names.items() if (d / n).exists()), default)


def detect(folder: Path, top: Path) -> list[dict]:
    """Gates for the tools a folder declares. `top` is the checkout root (lockfiles and shared config of a monorepo)."""
    dirs = [folder] if folder == top else [folder, top]
    out: list[dict] = []
    if (folder / "package.json").exists():
        deps: set[str] = set()
        for d in dirs:
            try:
                pkg = json.loads(_read(d / "package.json") or "{}")
            except ValueError:
                continue
            for k in ("dependencies", "devDependencies"):
                deps |= set(pkg.get(k) or {})
        x = _first(dirs, {"pnpm-lock.yaml": "pnpm exec", "yarn.lock": "yarn", "bun.lock": "bunx", "bun.lockb": "bunx"},
                   "npx --no-install")
        if (folder / "tsconfig.json").exists():
            out.append({"name": "types", "run": f"{x} tsc --noEmit"})
        if "@biomejs/biome" in deps:
            out.append({"name": "lint", "files": ["**/*.{ts,tsx,js,jsx,json,css}"],
                        "run": f"{x} biome check --no-errors-on-unmatched {{changed}}"})
        if "eslint" in deps:
            out.append({"name": "eslint", "files": [JS], "run": f"{x} eslint --no-warn-ignored {{changed}}"})
        if "prettier" in deps:
            out.append({"name": "format", "run": f"{x} prettier --check --ignore-unknown {{changed}}"})
        if "vitest" in deps:
            out.append({"name": "tests", "files": [JS], "run": f"{x} vitest related --run --passWithNoTests {{changed}}"})
        elif "jest" in deps:
            out.append({"name": "tests", "files": [JS], "run": f"{x} jest --passWithNoTests --findRelatedTests {{changed}}"})
    conf = "\n".join(_read(d / n) for d in dirs for n in ("pyproject.toml", "requirements.txt", "requirements-dev.txt", "setup.cfg"))
    if any((folder / n).exists() for n in ("pyproject.toml", "requirements.txt", "setup.py")):
        run = _first(dirs, {"uv.lock": "uv run ", "poetry.lock": "poetry run "}, "")
        has = lambda tool: re.search(rf"(?<![\w-]){tool}(?![\w-])", conf)  # noqa: E731
        py = {"files": ["**/*.py"]}
        if has("ruff"):
            out.append({"name": "ruff", **py, "run": f"{run}ruff check {{changed}}"})
            if not has("black"):
                out.append({"name": "format", **py, "run": f"{run}ruff format --check {{changed}}"})
        elif has("flake8"):
            out.append({"name": "flake8", **py, "run": f"{run}flake8 {{changed}}"})
        if has("black"):
            out.append({"name": "format", **py, "run": f"{run}black --check {{changed}}"})
        if has("mypy"):
            out.append({"name": "types", **py, "run": f"{run}mypy {{changed}}"})
        if has("pytest"):
            out.append({"name": "tests", "files": ["**/test_*.py", "**/*_test.py"], "run": f"{run}pytest -q {{changed}}"})
    if (folder / "go.mod").exists():
        go = {"files": ["**/*.go", "go.mod"]}
        out += [{"name": "gofmt", "files": ["**/*.go"], "run": 'f=$(gofmt -l {changed}); echo "$f"; test -z "$f"'},
                {"name": "vet", **go, "run": "go vet ./..."}, {"name": "tests", **go, "run": "go test ./..."}]
    if (folder / "Cargo.toml").exists():
        rs = {"files": ["**/*.rs", "**/Cargo.toml"]}
        out += [{"name": "format", **rs, "run": "cargo fmt --check"},
                {"name": "clippy", **rs, "run": "cargo clippy --all-targets -- -D warnings"},
                {"name": "tests", **rs, "run": "cargo test"}]
    seen: set[str] = set()  # a folder with two toolchains: keep the names unique
    for g in out:
        if g["name"] in seen:
            g["name"] = f"{g['name']}-2"
        seen.add(g["name"])
    return out


def as_toml(gate: dict) -> str:
    """One [[gates]] block; JSON strings and arrays are valid TOML."""
    order = [k for k in P.GATE_DEFAULTS if k in gate]
    return "\n".join(["[[gates]]", *(f"{k} = {json.dumps(gate[k], ensure_ascii=False)}" for k in order)])


# ---------------------------------------------------------------- commands

def context(a) -> tuple[Path, Any]:
    wt = toplevel(Path(a.wt))
    prof = profile_for(wt)
    if prof is None:
        raise GateError("no .agent-hq/profile.toml found for this checkout — run /agent-hq:init")
    return wt, prof


def cmd_run(a) -> int:
    wt, prof = context(a)
    entries = prof.checkout_repos(wt)
    if not entries:
        raise GateError(f"{wt} belongs to no [[repos]] entry of {prof.path}")
    if not is_clean(wt):
        raise GateError("uncommitted changes — commit first: the record is bound to a commit")
    untracked = git(wt, "ls-files", "--others", "--exclude-standard").splitlines()
    if untracked:
        print(f"note: {len(untracked)} untracked file(s) will not be pushed: {', '.join(untracked[:5])}")
    head, base = git(wt, "rev-parse", "HEAD"), a.base or default_base(wt, entries[0][0])
    files = changed_files(wt, base)
    if a.only:
        jobs = [j for j in jobs_for(prof, wt, files, True) if a.only in (j["name"], j["gate"]["name"])]
        if not jobs:
            known = ", ".join(j["name"] for j in jobs_for(prof, wt, None, True)) or "none"
            raise GateError(f"gate {a.only!r} does not apply to these changes (gates here: {known})")
        results = [run_job(j, wt, base, prof.project_root) for j in jobs]
        for j, r in zip(jobs, results):
            show_result(r, j["gate"]["on_fail"])
        return 0 if all(r["status"] == "pass" for r in results) else 1
    jobs = jobs_for(prof, wt, files, a.handoff)
    if not jobs:
        print("no [[gates]] apply to these changes" if prof.data["gates"] else
              "no [[gates]] in the profile: run the commands of the stack skills' section Gates "
              "(gates.py detect proposes entries)")
    results, began, progress = [], time.time(), Progress(prof, wt, head, a.handoff, jobs)
    for i, job in enumerate(jobs):
        progress.set(i, "running")
        r = run_job(job, wt, base, prof.project_root)
        results.append({**r, "run": job["gate"]["run"]})
        progress.set(i, r["status"], seconds=r["seconds"], note=r["note"], tail="\n".join(r["tail"].splitlines()[-12:]))
        show_result(r, job["gate"]["on_fail"])
        append_log(prof, "gate-results.jsonl", {"wt": wt.name, "head": head[:9], "gate": r["gate"], "mode": r["mode"],
                                                "status": r["status"], "note": r["note"], "seconds": r["seconds"]})
    progress.done()
    if git(wt, "rev-parse", "HEAD") != head or not is_clean(wt):
        raise GateError("the worktree changed while the gates ran — nothing recorded; commit and run them again")
    ok = all(r["pass"] for r in results)
    write_json(record_path(wt), {"head": head, "base": base, "handoff": a.handoff, "pass": ok, "files": len(files),
                                 "seconds": round(time.time() - began, 1), "at": stamp(), "results": results})
    print(f"gates {'GREEN' if ok else 'RED'} for {head[:9]} ({len(files)} changed files{', handoff' if a.handoff else ''})")
    return 0 if ok else 1


def cmd_check(a) -> int:
    ok, why = verdict(toplevel(Path(a.wt)), a.handoff)
    print(why)
    return 0 if ok else 1


def cmd_show(a) -> int:
    p = record_path(toplevel(Path(a.wt)))
    print(p.read_text(encoding="utf-8") if p.exists() else "no gate record")
    return 0


def cmd_list(a) -> int:
    wt, prof = context(a)
    jobs = jobs_for(prof, wt, None, True)
    for j in jobs:
        g = j["gate"]
        print(f"{j['name']:<20} {g['when']:<8} {g['mode']:<7} {g['run']}")
    if not jobs:
        print("no [[gates]] for this repo")
    return 0


def cmd_detect(a) -> int:
    try:
        prof = P.load()
    except P.ProfileError as e:
        raise GateError(str(e)) from e
    repos = [r for r in prof.repos if a.repo in (None, r["key"])]
    if not repos:
        raise GateError(f"no [[repos]] entry {a.repo!r}" if a.repo else "no [[repos]] in the profile")
    for r in repos:
        have = {g["name"] for g in prof.data["gates"] if g["repo"] in ("", r["key"])}
        top, _ = prof.git_location(r)
        folder = prof.resolve_path(r["path"])
        found = [g for g in detect(folder, top or folder) if g["name"] not in have]
        print(f"# {r['key']}: {'proposed gates' if found else 'nothing (more) detected'}")
        for g in found:
            print(as_toml({**g, "repo": r["key"]} if len(prof.repos) > 1 else g) + "\n")
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="gates.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("run", cmd_run), ("check", cmd_check), ("show", cmd_show), ("list", cmd_list)):
        s = sub.add_parser(name)
        s.add_argument("--wt", default=".", help="worktree (default: current folder)")
        if name == "run":
            s.add_argument("--base", help="base ref (default: the repo's base from the profile on its remote)")
            s.add_argument("--only", metavar="NAME", help="try one gate, no record")
        if name in ("run", "check"):
            s.add_argument("--handoff", action="store_true", help="with the handoff gates (before the first push)")
        s.set_defaults(fn=fn)
    s = sub.add_parser("hook", help="the push gate as git pre-push hook of a checkout")
    s.add_argument("--wt", default=".", help="checkout (default: current folder)")
    s.add_argument("--remove", action="store_true")
    s.set_defaults(fn=cmd_hook)
    s = sub.add_parser("pre-push", help="called by git")
    s.set_defaults(fn=cmd_pre_push)
    s = sub.add_parser("detect")
    s.add_argument("--repo", help="[[repos]] key (default: all)")
    s.set_defaults(fn=cmd_detect)
    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except GateError as e:
        print(f"gates: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
