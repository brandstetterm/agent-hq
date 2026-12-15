#!/usr/bin/env python3
"""Mutation gate for agent-hq: do the tests notice when the changed lines break? (StrykerJS)

  mutation.py --base REF [--min 90] [--few 20] [--max-missed 2] [--exec "pnpm exec"] FILE ...

Copied into a project as .agent-hq/gates/mutation.py by /agent-hq:add-gate; change it there as you like. Run by gates.py:
  run = "python3 {project}/.agent-hq/gates/mutation.py --base {base} --min 90 {changed}"
It mutates only the lines changed since REF and runs only the unit tests of those files: their own (`<file>.test.ts[x]`,
`<file>.*.test.ts[x]`, also .spec, the same below __tests__/ and tests/unit/) and the ones changed since REF. Whole
files would count old gaps, and all related tests take minutes for a central file. Type checkers are off (memory).
With fewer than --few mutants a percentage says little: then at most --max-missed may survive.
Needs a working Stryker setup (stryker.config.*) with a version that knows the option `testFiles` (tried with 10.1).
Exit codes: 0 passed, 1 too many survivors or no unit test, 2 Stryker did not run. Python >= 3.9, standard library only.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

TEST = re.compile(r"\.(test|spec)\.tsx?$")
NOT_UNIT = ("tests/integration/", "tests/e2e/", "cypress/", "e2e/")
SHOWN = 30


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def safe(path: str) -> str:
    """Stryker reads paths as globs and has no escape: special characters (`[id]`, `(group)`) become `?`."""
    return re.sub(r"[\[\](){}*?!+@]", "?", path)


def ranges(diff: str) -> list[tuple[str, int, int]]:
    """(file, first, last) of the added or changed lines in a `git diff -U0`."""
    out, path = [], None
    for line in diff.splitlines():
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else None
        elif path and line.startswith("@@"):
            m = re.match(r"@@ -\S+ \+(\d+)(?:,(\d+))? @@", line)
            if m and int(m[2] or 1):
                out.append((path, int(m[1]), int(m[1]) + int(m[2] or 1) - 1))
    return out


def tests_for(files: list[str], changed: list[str]) -> list[str]:
    out = {f for f in changed if TEST.search(f) and not f.startswith(NOT_UNIT)}
    for f in files:
        stem = re.sub(r"\.tsx?$", "", f)
        folder, name = os.path.split(stem)
        for root in (stem, f"tests/unit/{stem}", os.path.join(folder, "__tests__", name)):
            for kind in ("test", "spec"):
                for ext in ("ts", "tsx"):
                    out |= set(glob.glob(f"{glob.escape(root)}.{kind}.{ext}") + glob.glob(f"{glob.escape(root)}.*.{kind}.{ext}"))
    return sorted(out)


def runner() -> list[str]:
    """How this repo starts a local binary, by its lockfile (also above a workspace member)."""
    for d in (Path.cwd(), *Path.cwd().parents):
        for lock, cmd in (("pnpm-lock.yaml", "pnpm exec"), ("yarn.lock", "yarn"), ("bun.lock", "bunx"), ("bun.lockb", "bunx"),
                          ("package-lock.json", "npx --no-install")):
            if (d / lock).exists():
                return cmd.split()
        if (d / ".git").exists():
            break
    return ["npx", "--no-install"]


def stryker_config() -> str:
    """JavaScript expression for the repo's own Stryker config."""
    for stem in ("stryker.config", "stryker.conf", ".stryker.config", ".stryker.conf"):
        for ext in ("mjs", "js", "cjs"):
            p = Path.cwd() / f"{stem}.{ext}"
            if p.exists():
                return f"(await import({json.dumps(p.as_uri())})).default"
        p = Path.cwd() / f"{stem}.json"
        if p.exists():
            return p.read_text(encoding="utf-8")
    return "{}"


def judge(report: dict, minimum: float, few: int, max_missed: int) -> tuple[bool, str, list[str]]:
    """(passed, short result, survivors)"""
    caught, missed = 0, []
    for path, f in report["files"].items():
        lines = f["source"].splitlines()
        for m in f["mutants"]:
            if m["status"] in ("Killed", "Timeout"):
                caught += 1
            elif m["status"] in ("Survived", "NoCoverage"):
                n = m["location"]["start"]["line"]
                new = " ".join((m.get("replacement") or "").split())[:60]
                missed.append(f"{path}:{n} {m['mutatorName']}: {lines[n - 1].strip()[:90]}  →  {new or '(removed)'}"
                              f"{' [no test runs this line]' if m['status'] == 'NoCoverage' else ''}")
    total = caught + len(missed)
    if not total:
        return True, "nothing to mutate", []
    ok = len(missed) <= max_missed if total < few else 100 * caught / total >= minimum
    share = f"{int(100 * caught / total)} % ({caught}/{total})"
    if total < few and 100 * caught / total < minimum:  # say which rule decided
        share += f", below {few} mutants {max_missed} may survive"
    return ok, share, missed


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Mutation gate on changed lines")
    ap.add_argument("--base", required=True)
    ap.add_argument("--min", type=float, default=90)
    ap.add_argument("--few", type=int, default=20)
    ap.add_argument("--max-missed", type=int, default=2)
    ap.add_argument("--concurrency", type=int, default=6)
    ap.add_argument("--exec", default="", help="how to start local binaries (default: by lockfile)")
    ap.add_argument("files", nargs="+")
    a = ap.parse_args(argv)
    changed = ranges(git("diff", "--relative", "-U0", "--no-color", "--no-ext-diff", "--diff-filter=ACMR", f"{a.base}..HEAD", "--", *a.files))
    if not changed:
        print("::gate nothing to mutate")
        return 0
    tests = tests_for(a.files, git("diff", "--relative", "--name-only", "--diff-filter=ACMR", f"{a.base}..HEAD").splitlines())
    if not tests:  # an empty list would make Stryker run the whole suite
        print(f"::gate no unit tests\nNo unit test belongs to: {', '.join(a.files)}")
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        report, conf = Path(tmp) / "report.json", Path(tmp) / "stryker.gate.mjs"
        over = {"mutate": [f"{safe(f)}:{x}-{y}" for f, x, y in changed], "testFiles": [safe(t) for t in tests],
                "checkers": [], "incremental": False, "concurrency": a.concurrency, "reporters": ["json"],
                "jsonReporter": {"fileName": str(report)}, "thresholds": {"high": 90, "low": 60, "break": None}}
        conf.write_text(f"const base = {stryker_config()};\nexport default {{ ...base, ...{json.dumps(over)} }};\n", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith("STRYKER_")}
        env["NODE_OPTIONS"] = f"{env.get('NODE_OPTIONS', '')} --max-old-space-size=4096".strip()
        r = subprocess.run([*(a.exec.split() or runner()), "stryker", "run", str(conf)], capture_output=True, text=True, env=env)
        if r.returncode or not report.exists():
            print("::gate did not run\n" + "\n".join((r.stdout + r.stderr).strip().splitlines()[-25:]))
            return 2
        ok, short, missed = judge(json.loads(report.read_text(encoding="utf-8")), a.min, a.few, a.max_missed)
    print(f"::gate {short}")
    if missed:
        print(f"Changes to these lines that no test noticed (target: {a.min:g} %, below {a.few} mutants at most {a.max_missed}):")
        print("\n".join(missed[:SHOWN]) + (f"\n… and {len(missed) - SHOWN} more" if len(missed) > SHOWN else ""))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
