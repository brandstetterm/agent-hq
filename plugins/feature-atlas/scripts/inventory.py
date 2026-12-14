#!/usr/bin/env python3
"""Inventory for building a Feature Atlas: pin the code, assign every source file to one area, cut reading parts.

  inventory.py [--profile P] [--work DIR] plan [--areas FILE] [--cap N] [--commit KEY=REF ...] [--repin] [--worktree]
  inventory.py ... cost [AREA ...]       agents and lines for the named areas (default: all)
  inventory.py ... status [AREA ...]     build progress read from the files in the work folder; next step per area
  inventory.py ... findings AREA         write the area's verifier results into `Feature Atlas - Findings.md`
  inventory.py ... baseline [--force]    write the pinned commits as baseline `commits` into `Feature Atlas.md`
  inventory.py ... clean                 remove the source worktrees `plan` created (notes stay)

`plan` is deterministic: the same commits and the same areas file give the same parts. It
1. pins one commit per profile repo key (`--commit KEY=REF`, else `<remote>/<base>`, else `<base>`) and keeps it in
   `pinned.json`, so a rerun reads the same code; `--repin` resolves the refs again;
2. provides a read-only source tree per repo: the checkout itself when it is clean and at the pinned commit, else a
   detached `git worktree` under `<work>/src/` (`--worktree` always uses a worktree);
3. lists the tracked files at that commit, drops tests, vendored, generated, hidden and non-source files, and assigns
   each remaining file to the first area of the areas file whose globs match (`atlas-areas.toml` in the atlas folder);
4. cuts each area into reading parts of at most `cap` lines per repo key (default 16000) and writes `manifest.json`,
   `parts/<part id>.txt` (`<lines>\\t<key>:<path>`) and `unassigned.txt` into the work folder.

The work folder (default `<project root>/.agent-hq/atlas-build`) holds everything of a build that is not a card:
pinned.json, manifest.json, parts/, unassigned.txt, src/ (worktrees), graph/<key>/ (optional graphify output),
notes/<area>/<part id>.md (reader notes), areas/<area>/author.json and verify*.json (author and verifier results).
It ignores itself in git. Python >= 3.9, standard library only.
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _toml  # noqa: E402
import atlas  # noqa: E402  (profile, repos, frontmatter)

DEFAULT_CAP = 16000
FINDINGS_NOTE = "Feature Atlas - Findings.md"
DEFAULT_WORK = ".agent-hq/atlas-build"
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")
DEFAULT_EXTENSIONS = {
    ".py", ".pyi", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue", ".svelte", ".go", ".rs", ".java", ".kt",
    ".kts", ".scala", ".groovy", ".rb", ".php", ".cs", ".fs", ".swift", ".m", ".mm", ".c", ".h", ".cc", ".cpp",
    ".hpp", ".ex", ".exs", ".erl", ".clj", ".dart", ".lua", ".sql", ".graphql", ".gql", ".proto", ".html", ".css",
    ".scss", ".sass", ".less", ".sh",
}
# Folders and files that are not product source: vendored, built, generated, hidden.
# Only tracked files are listed, so build output that git ignores never shows up anyway.
DEFAULT_EXCLUDE = ["**/node_modules/**", "**/vendor/**", "**/third_party/**", "**/dist/**", "**/__generated__/**",
                   "**/generated/**", "**/.*/**", "**/.*", "**/*.min.js", "**/*.min.css", "**/*.map"]
TEST = re.compile(
    r"(^|/)(tests?|__tests__|__mocks__|specs?|e2e|cypress|playwright|fixtures|testdata|testing)/"
    r"|\.(test|spec|stories|story)\.[^/]+$|(^|/)test_[^/]*\.py$|_test\.(py|go|rb|exs?)$|(^|/)conftest\.py$"
    r"|(Test|Tests|IT)\.(java|kt|scala|cs)$|_spec\.rb$")


# ---------------------------------------------------------------------------------------------------------------------
# Helpers


def git(cwd: Path, *args: str, check: bool = True) -> str | None:
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    if r.returncode != 0:
        if check:
            sys.exit(f"git {' '.join(args)} failed in {cwd}: {r.stderr.strip()[:300]}")
        return None
    return r.stdout.strip()


def glob_re(pattern: str) -> re.Pattern:
    """Glob on a path relative to the repo key's folder: `**` spans folders, `*` and `?` stay inside one, a trailing
    `/` or a pattern without wildcards also matches everything below that folder."""
    pat = pattern.strip()
    while pat.startswith("./"):
        pat = pat[2:]
    pat = pat or "**"
    if not any(c in pat for c in "*?["):
        return re.compile(re.escape(pat.rstrip("/")) + r"(?:/.*)?\Z")
    if pat.endswith("/"):
        pat += "**"
    out, i = "", 0
    while i < len(pat):
        if pat.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pat.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pat[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pat[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(pat[i]), i + 1
    return re.compile(out + r"\Z")


def is_test(path: str) -> bool:
    return bool(TEST.search(path))


def count_lines(path: Path) -> int | None:
    """Line count, None for binary files."""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if b"\0" in data[:8192]:
        return None
    return data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


class Ctx:
    def __init__(self, a):
        self.cfg = atlas.load_config(a.profile)
        self.work = Path(a.work).expanduser().resolve() if a.work else self.cfg.project_root / DEFAULT_WORK
        self.work.mkdir(parents=True, exist_ok=True)
        ignore = self.work / ".gitignore"
        if not ignore.exists():
            ignore.write_text("# feature-atlas build folder: scratch, never committed\n*\n", encoding="utf-8")

    def manifest(self) -> dict:
        m = read_json(self.work / "manifest.json")
        if m is None:
            sys.exit(f"no manifest in {self.work}: run `inventory.py plan` first")
        return m


# ---------------------------------------------------------------------------------------------------------------------
# Areas file


def load_areas(path: Path, repo_keys: list[str]) -> tuple[list[dict], dict]:
    if not path.exists():
        sys.exit(f"areas file missing: {path} (the atlas-build skill proposes areas and writes it)")
    try:
        data = _toml.loads(path.read_text(encoding="utf-8"))
    except _toml.TOMLDecodeError as e:
        sys.exit(f"{path}: invalid TOML: {e}")
    errors, areas, seen = [], [], set()
    for n, a in enumerate(data.get("areas") or [], 1):
        slug = str(a.get("slug") or "")
        if not SLUG.match(slug):
            errors.append(f"area {n}: slug {slug!r} must be lowercase letters, digits and dashes")
        elif slug in seen:
            errors.append(f"area {n}: duplicate slug {slug!r}")
        seen.add(slug)
        paths = a.get("paths") or {}
        if not isinstance(paths, dict) or not paths:
            errors.append(f"area {slug or n}: `paths` must map repo keys to glob lists")
            paths = {}
        rules = []
        for key, globs in paths.items():
            if key != "*" and key not in repo_keys:
                errors.append(f"area {slug}: unknown repo key {key!r} (profile keys: {', '.join(repo_keys)})")
            for g in [globs] if isinstance(globs, str) else list(globs or []):
                rules.append((key, str(g), glob_re(str(g))))
        areas.append({"slug": slug, "title": str(a.get("title") or slug), "rules": rules})
    if not areas:
        errors.append("no [[areas]] defined")
    if errors:
        sys.exit(f"{path}:\n  " + "\n  ".join(errors))
    return areas, data.get("inventory") or {}


# ---------------------------------------------------------------------------------------------------------------------
# Pinning and source trees


def resolve_commit(repo, ref: str | None) -> tuple[str, str]:
    ref = ref or atlas.head_ref(repo)
    if not ref:
        sys.exit(f"repo {repo.key}: neither {repo.remote}/{repo.base} nor {repo.base} exists; pass --commit "
                 f"{repo.key}=<ref>")
    sha = git(repo.path, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False)
    if not sha:
        sys.exit(f"repo {repo.key}: cannot resolve {ref!r}")
    return ref, sha


def is_clean_at(top: Path, sha: str) -> bool:
    head = git(top, "rev-parse", "HEAD", check=False)
    return head == sha and git(top, "status", "--porcelain", "--untracked-files=no", check=False) == ""


def ensure_tree(ctx: Ctx, top: Path, sha: str, force_worktree: bool, created: list[dict]) -> tuple[Path, str]:
    if not force_worktree and is_clean_at(top, sha):
        return top, "checkout"
    dest = ctx.work / "src" / f"{top.name}-{sha[:10]}"
    if dest.exists():
        if git(dest, "rev-parse", "HEAD", check=False) != sha:
            sys.exit(f"{dest} exists but is not at {sha[:10]}; run `inventory.py clean` and plan again")
    else:
        dest.parent.mkdir(parents=True, exist_ok=True)
        git(top, "worktree", "add", "--detach", "--quiet", str(dest), sha)
    if not any(w["path"] == str(dest) for w in created):
        created.append({"path": str(dest), "git_root": str(top)})
    return dest, "worktree"


def pin(ctx: Ctx, a) -> dict:
    path = ctx.work / "pinned.json"
    old = read_json(path)
    overrides = {}
    for item in a.commit or []:
        key, _, ref = item.partition("=")
        if key not in ctx.cfg.repos or not ref:
            sys.exit(f"--commit {item!r}: expected KEY=REF with a profile repo key ({', '.join(ctx.cfg.repos)})")
        overrides[key] = ref
    if old and not a.repin:
        missing = [k for k in ctx.cfg.repos if k not in old["repos"]]
        changed = [k for k, ref in overrides.items() if k in old["repos"] and
                   resolve_commit(ctx.cfg.repos[k], ref)[1] != old["repos"][k]["commit"]]
        if changed:
            sys.exit(f"pinned.json pins other commits for {', '.join(changed)}; pass --repin to move the build")
        if not missing:
            return refresh_trees(ctx, old, a.worktree)
    pinned = {"pinned_at": datetime.date.today().isoformat(), "repos": {},
              "worktrees": list((old or {}).get("worktrees") or [])}
    for key, repo in ctx.cfg.repos.items():
        if old and not a.repin and key in old["repos"]:
            pinned["repos"][key] = old["repos"][key]
            continue
        top_s = git(repo.path, "rev-parse", "--show-toplevel", check=False) if repo.path.is_dir() else None
        if not top_s:
            sys.exit(f"repo {key}: {repo.path} is not inside a git checkout")
        top = Path(top_s).resolve()
        ref, sha = resolve_commit(repo, overrides.get(key))
        sub = repo.path.relative_to(top).as_posix() if repo.path != top else ""
        pinned["repos"][key] = {"ref": ref, "commit": sha, "git_root": str(top), "subdir": sub}
    if old and a.repin:
        moved = [k for k in pinned["repos"] if k in old["repos"] and pinned["repos"][k]["commit"] != old["repos"][k]["commit"]]
        if moved:
            print(f"repinned {', '.join(moved)}: reader notes written before refer to the old commit")
    return refresh_trees(ctx, pinned, a.worktree)


def refresh_trees(ctx: Ctx, pinned: dict, force_worktree: bool) -> dict:
    for key, r in pinned["repos"].items():
        tree, mode = ensure_tree(ctx, Path(r["git_root"]), r["commit"], force_worktree, pinned["worktrees"])
        r["tree"], r["mode"] = str(tree), mode
        r["source"] = str(tree / r["subdir"]) if r["subdir"] else str(tree)
        r["short"] = git(tree, "rev-parse", "--short", r["commit"])
    write_json(ctx.work / "pinned.json", pinned)
    return pinned


# ---------------------------------------------------------------------------------------------------------------------
# plan


def collect(source: Path, extensions: set[str], exclude: list[re.Pattern], include_tests: bool):
    """Yield (path, lines) for every tracked source file below `source`, and count what was dropped."""
    listed = git(source, "ls-files", "-z", "--", ".")
    dropped = {"tests": 0, "excluded": 0, "not source": 0, "binary": 0}
    files = []
    for rel in sorted(p for p in (listed or "").split("\0") if p):
        if Path(rel).suffix.lower() not in extensions:
            dropped["not source"] += 1
        elif any(x.match(rel) for x in exclude):
            dropped["excluded"] += 1
        elif not include_tests and is_test(rel):
            dropped["tests"] += 1
        else:
            n = count_lines(source / rel)
            if n is None:
                dropped["binary"] += 1
            else:
                files.append((rel, n))
    return files, dropped


def cut(items: list[tuple[str, int]], cap: int) -> list[list[tuple[str, int]]]:
    """Sequential cut in path order; a small tail (< cap/4) joins the previous part."""
    parts, cur, cur_n = [], [], 0
    for p, n in items:
        if cur and cur_n + n > cap:
            parts.append(cur)
            cur, cur_n = [], 0
        cur.append((p, n))
        cur_n += n
    if cur:
        parts.append(cur)
    if len(parts) > 1 and sum(n for _, n in parts[-1]) < cap / 4 and \
            sum(n for _, n in parts[-2]) + sum(n for _, n in parts[-1]) <= cap * 1.25:
        tail = parts.pop()
        parts[-1].extend(tail)
    return parts


def cmd_plan(ctx: Ctx, a) -> None:
    areas_file = Path(a.areas).expanduser().resolve() if a.areas else ctx.cfg.atlas / atlas.AREAS_FILE
    keys = list(ctx.cfg.repos)
    areas, inv = load_areas(areas_file, keys)
    cap = int(a.cap or inv.get("cap") or DEFAULT_CAP)
    extensions = {e if e.startswith(".") else "." + e for e in (inv.get("extensions") or DEFAULT_EXTENSIONS)}
    extensions |= {e if e.startswith(".") else "." + e for e in inv.get("extra_extensions") or []}
    exclude = [glob_re(g) for g in DEFAULT_EXCLUDE + list(inv.get("exclude") or [])]
    pinned = pin(ctx, a)

    assigned: dict[str, dict[str, list]] = {x["slug"]: {k: [] for k in keys} for x in areas}
    unassigned, used_rules, dropped_total = [], set(), {}
    for key in keys:
        files, dropped = collect(Path(pinned["repos"][key]["source"]), extensions, exclude,
                                 bool(inv.get("include_tests")))
        for k, v in dropped.items():
            dropped_total[k] = dropped_total.get(k, 0) + v
        for rel, n in files:
            hit = next(((x["slug"], (x["slug"], rk, g)) for x in areas for rk, g, rx in x["rules"]
                        if rk in (key, "*") and rx.match(rel)), None)
            if hit:
                assigned[hit[0]][key].append((rel, n))
                used_rules.add(hit[1])
            else:
                unassigned.append((key, rel, n))

    parts_dir = ctx.work / "parts"
    parts_dir.mkdir(exist_ok=True)
    for old in parts_dir.glob("*.txt"):
        old.unlink()
    out_areas = []
    for x in areas:
        plist = []
        for key in keys:
            for i, part in enumerate(cut(assigned[x["slug"]][key], cap), 1):
                pid = f"{x['slug']}--{key}-{i:02d}"
                (parts_dir / f"{pid}.txt").write_text("".join(f"{n}\t{key}:{p}\n" for p, n in part), encoding="utf-8")
                plist.append({"id": pid, "repo": key, "files": len(part), "lines": sum(n for _, n in part),
                              "first": part[0][0], "last": part[-1][0]})
        out_areas.append({"slug": x["slug"], "title": x["title"], "files": sum(p["files"] for p in plist),
                          "lines": sum(p["lines"] for p in plist), "parts": plist})
    (ctx.work / "unassigned.txt").write_text("".join(f"{n}\t{k}:{p}\n" for k, p, n in unassigned), encoding="utf-8")
    unused = [f"{x['slug']} {k}: {g}" for x in areas for k, g, _ in x["rules"] if (x["slug"], k, g) not in used_rules]
    manifest = {
        "generated": datetime.datetime.now().isoformat(timespec="seconds"), "cap": cap,
        "areas_file": str(areas_file),
        "commits": {k: r["commit"] for k, r in pinned["repos"].items()},
        "short": {k: r["short"] for k, r in pinned["repos"].items()},
        "sources": {k: r["source"] for k, r in pinned["repos"].items()},
        "areas": out_areas,
        "unassigned": {"files": len(unassigned), "lines": sum(n for _, _, n in unassigned)},
        "dropped": dropped_total, "unused_patterns": unused,
    }
    write_json(ctx.work / "manifest.json", manifest)

    print(f"work folder {ctx.work}")
    for k, r in pinned["repos"].items():
        print(f"  {k}: {r['short']} ({r['ref']}) read from {r['source']} [{r['mode']}]")
    print(f"\n{'area':32s} {'files':>6s} {'lines':>8s} {'parts':>5s}")
    for x in out_areas:
        print(f"{x['slug']:32s} {x['files']:6d} {x['lines']:8d} {len(x['parts']):5d}")
    tot_l = sum(x["lines"] for x in out_areas)
    print(f"{'TOTAL':32s} {sum(x['files'] for x in out_areas):6d} {tot_l:8d} "
          f"{sum(len(x['parts']) for x in out_areas):5d}   (cap {cap} lines per part)")
    print("dropped: " + ", ".join(f"{k} {v}" for k, v in dropped_total.items()))
    if unassigned:
        groups: dict[str, list[int]] = {}
        for k, p, n in unassigned:
            g = groups.setdefault(f"{k}:{'/'.join(p.split('/')[:2]) if '/' in p else p}", [0, 0])
            g[0], g[1] = g[0] + 1, g[1] + n
        print(f"\nUNASSIGNED {len(unassigned)} files, {manifest['unassigned']['lines']} lines "
              f"(full list: {ctx.work / 'unassigned.txt'}); largest folders:")
        for name, (f, n) in sorted(groups.items(), key=lambda x: -x[1][1])[:12]:
            print(f"  {n:7d} lines {f:5d} files  {name}")
    else:
        print("\nunassigned: none")
    if unused:
        print("patterns that matched no file (first match wins, so an earlier area may have taken them): "
              + "; ".join(unused[:15]))
    print()
    print_cost(manifest, [x["slug"] for x in out_areas])


# ---------------------------------------------------------------------------------------------------------------------
# cost, status, baseline, clean


def pick(manifest: dict, slugs: list[str]) -> list[dict]:
    by = {x["slug"]: x for x in manifest["areas"]}
    bad = [s for s in slugs if s not in by]
    if bad:
        sys.exit(f"unknown area {', '.join(bad)}; areas: {', '.join(by)}")
    return [by[s] for s in slugs] if slugs else manifest["areas"]


def print_cost(manifest: dict, slugs: list[str], parallel: int = 4) -> None:
    sel = pick(manifest, slugs)
    lines = sum(x["lines"] for x in sel)
    parts = sum(len(x["parts"]) for x in sel)
    n = len(sel)
    print(f"COST {'all areas' if len(sel) == len(manifest['areas']) else ', '.join(x['slug'] for x in sel)}: "
          f"{lines} lines in {parts} parts -> {parts} readers + {n} authors + {n} verifiers = {parts + 2 * n} agents; "
          f"reading in {-(-parts // parallel) if parts else 0} waves of up to {parallel}")


def cmd_cost(ctx: Ctx, a) -> None:
    m = ctx.manifest()
    for x in pick(m, a.areas):
        print(f"{x['slug']:32s} {x['lines']:8d} lines {len(x['parts']):3d} parts -> {len(x['parts']) + 2} agents")
    print_cost(m, a.areas)


def part_state(ctx: Ctx, slug: str, pid: str) -> str:
    p = ctx.work / "notes" / slug / f"{pid}.md"
    if not p.exists():
        return "todo"
    return "done" if "## File ledger" in p.read_text(encoding="utf-8", errors="replace") else "started"


def cmd_status(ctx: Ctx, a) -> None:
    m = ctx.manifest()
    pinned = read_json(ctx.work / "pinned.json") or {"repos": {}}
    for k, r in pinned["repos"].items():
        if r.get("mode") == "checkout" and not is_clean_at(Path(r["git_root"]), r["commit"]):
            print(f"! {k}: the checkout moved or has changes since it was pinned; run `inventory.py plan --worktree`")
        graph = ctx.work / "graph" / k / "graphify-out" / "graph.json"
        print(f"  {k}: {r.get('short', r['commit'][:7])} from {r.get('source')} [{r.get('mode')}], "
              f"graph {'yes' if graph.exists() else 'no'}")
    known = {p["id"] for x in m["areas"] for p in x["parts"]}
    for x in pick(m, a.areas):
        states = {p["id"]: part_state(ctx, x["slug"], p["id"]) for p in x["parts"]}
        done = sum(s == "done" for s in states.values())
        author = read_json(ctx.work / "areas" / x["slug"] / "author.json")
        titles = [str(c.get("title")) for c in (author or {}).get("cards") or []]
        verified = verified_cards(ctx, x["slug"])
        left = [t for t in titles if t not in verified]
        if done < len(states):
            nxt = "read " + ", ".join(pid for pid, s in states.items() if s != "done")
        elif not author:
            nxt = "author"
        elif left:
            nxt = f"verify ({len(left)} of {len(titles)} cards left)"
        else:
            nxt = "done (findings, index, baseline)"
        line = f"{x['slug']:32s} parts {done}/{len(states)}  cards {len(titles) if author else '-'}"
        if verified:
            checked, wrong = claims(verified.values())
            line += f"  verified {checked} claims, {wrong} wrong" + (f" ({100 * wrong / checked:.1f} %)" if checked else "")
        print(f"{line}  -> next: {nxt}")
    notes = ctx.work / "notes"
    orphans = sorted(p.stem for p in notes.rglob("*.md") if p.stem not in known) if notes.exists() else []
    if orphans:
        print(f"! notes for parts that are not in the manifest (areas or cap changed): {', '.join(orphans[:10])}")


def verify_files(ctx: Ctx, slug: str) -> list[dict]:
    """Verifier results of an area: verify.json, or verify-<n>.json per card group."""
    return [d for f in sorted((ctx.work / "areas" / slug).glob("verify*.json")) for d in [read_json(f)] if d]


def verified_cards(ctx: Ctx, slug: str) -> dict[str, dict]:
    return {str(c.get("title")): c for d in verify_files(ctx, slug) for c in d.get("cards") or []}


def claims(cards) -> tuple[int, int]:
    cards = list(cards)
    return (sum(int(c.get("claims_checked") or 0) for c in cards), sum(int(c.get("claims_wrong") or 0) for c in cards))


def cmd_findings(ctx: Ctx, a) -> None:
    """Write (or replace) the area's section in `Feature Atlas - Findings.md` from the verifier results."""
    m = ctx.manifest()
    area = pick(m, [a.area])[0]
    results = verify_files(ctx, area["slug"])
    cards = verified_cards(ctx, area["slug"])
    if not cards:
        sys.exit(f"no verifier results in {ctx.work / 'areas' / area['slug']}")
    note = ctx.cfg.atlas / FINDINGS_NOTE
    if not note.exists():
        sys.exit(f"{note} missing: run `atlas.py init`")
    checked, wrong = claims(cards.values())
    date = max((str(d.get("date") or "") for d in results), default="") or datetime.date.today().isoformat()
    start, end = f"<!-- atlas-build:{area['slug']}:start -->", f"<!-- atlas-build:{area['slug']}:end -->"
    rows = [start, f"## {area['title']}", "",
            f"Verified {date} at {', '.join(f'{k} {v}' for k, v in m['short'].items())}: {len(cards)} cards, "
            f"{checked} claims checked, {wrong} wrong" + (f" ({100 * wrong / checked:.1f} %)." if checked else "."), "",
            "| Card | Claims checked | Wrong | Fixed | Status |", "|---|---:|---:|---:|---|"]
    for title, c in sorted(cards.items()):
        path = str(c.get("path") or "")
        label = atlas.md_link(title, path) if path else title
        rows.append(f"| {label} | {int(c.get('claims_checked') or 0)} | {int(c.get('claims_wrong') or 0)} | "
                    f"{int(c.get('claims_fixed') or 0)} | {c.get('status') or '?'} |")
    found = [str(f) for d in results for f in d.get("findings") or []]
    rows += ["", "Findings:" if found else "Findings: none.", *[f"- {f}" for f in found], end]
    text = note.read_text(encoding="utf-8")
    i, j = text.find(start), text.find(end)
    block = "\n".join(rows)
    text = text[:i] + block + text[j + len(end):] if 0 <= i < j else text.rstrip("\n") + "\n\n" + block + "\n"
    note.write_text(text, encoding="utf-8")
    print(f"{FINDINGS_NOTE}: section {area['title']} written ({len(cards)} cards, {checked} claims, {wrong} wrong, "
          f"{len(found)} findings)")


def cmd_baseline(ctx: Ctx, a) -> None:
    pinned = read_json(ctx.work / "pinned.json")
    if not pinned:
        sys.exit("nothing pinned: run `inventory.py plan` first")
    entry = ctx.cfg.atlas / atlas.ENTRY_NOTE
    if not entry.exists():
        sys.exit(f"{entry} missing: run `atlas.py init`")
    text = entry.read_text(encoding="utf-8")
    have = atlas.frontmatter(text)[0].get("commits")
    if have and not a.force:
        print(f"baseline already set ({have}), unchanged; cards carry their own commits (--force overwrites)")
        return
    value = "{" + ", ".join(f'{k}: "{r["short"]}"' for k, r in pinned["repos"].items()) + "}"
    new, n = re.subn(r"^commits:.*$", lambda _: f"commits: {value}   # baseline: commit per repo key the atlas was "
                                                 f"first written at", text, count=1, flags=re.M)
    if not n:
        if not text.startswith("---"):
            sys.exit(f"{entry} has no frontmatter; add `commits: {value}` by hand")
        new = text.replace("---\n", f"---\ncommits: {value}\n", 1)
    entry.write_text(new, encoding="utf-8")
    print(f"baseline commits {value} written to {entry}")


def cmd_clean(ctx: Ctx, a) -> None:
    pinned = read_json(ctx.work / "pinned.json")
    if not pinned:
        print("nothing pinned, nothing to clean")
        return
    tops = {r["git_root"] for r in pinned["repos"].values()}
    for wt in pinned.get("worktrees") or []:
        if Path(wt["path"]).exists():
            git(Path(wt["git_root"]), "worktree", "remove", "--force", wt["path"], check=False)
        print(f"  removed {wt['path']}")
        tops.add(wt["git_root"])
    for t in tops:
        git(Path(t), "worktree", "prune", check=False)
    pinned["worktrees"] = []
    for r in pinned["repos"].values():
        if r.get("mode") == "worktree":
            r["mode"], r["tree"], r["source"] = "removed", None, None
    write_json(ctx.work / "pinned.json", pinned)
    print("source worktrees removed; notes, manifest and results stay (plan recreates the trees)")


# ---------------------------------------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--profile", help="path to .agent-hq/profile.toml (default: env AGENT_HQ_PROFILE, then walk up)")
    p.add_argument("--work", help=f"build folder (default <project root>/{DEFAULT_WORK})")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("plan", help="pin commits, prepare source trees, assign files to areas, cut reading parts")
    s.add_argument("--areas", help="areas file (default <atlas>/atlas-areas.toml)")
    s.add_argument("--cap", type=int, help=f"max lines per reading part (default [inventory] cap or {DEFAULT_CAP})")
    s.add_argument("--commit", action="append", metavar="KEY=REF", help="pin this repo key at REF")
    s.add_argument("--repin", action="store_true", help="resolve the refs again instead of reusing pinned.json")
    s.add_argument("--worktree", action="store_true", help="always read from a worktree, even from a clean checkout")
    s.set_defaults(fn=cmd_plan)
    s = sub.add_parser("cost", help="agents and lines for the named areas")
    s.add_argument("areas", nargs="*")
    s.set_defaults(fn=cmd_cost)
    s = sub.add_parser("status", help="build progress per area and the next step")
    s.add_argument("areas", nargs="*")
    s.set_defaults(fn=cmd_status)
    s = sub.add_parser("findings", help="write the area's verification section into Feature Atlas - Findings.md")
    s.add_argument("area")
    s.set_defaults(fn=cmd_findings)
    s = sub.add_parser("baseline", help="write the pinned commits into Feature Atlas.md (only when empty)")
    s.add_argument("--force", action="store_true")
    s.set_defaults(fn=cmd_baseline)
    s = sub.add_parser("clean", help="remove the source worktrees created by plan")
    s.set_defaults(fn=cmd_clean)
    a = p.parse_args(argv)
    for attr in ("repin", "worktree", "commit", "areas", "area"):
        if not hasattr(a, attr):
            setattr(a, attr, None)
    a.fn(Ctx(a), a)


if __name__ == "__main__":
    main()
