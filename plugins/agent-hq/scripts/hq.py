#!/usr/bin/env python3
"""hq.py — bookkeeping for the agent-hq build and office teams.

Leads, members and the archivist update the work files (board, timelogs, desk) through this script instead of
reading and editing large Markdown files by hand. Python ≥ 3.9 stdlib only; `metrics` additionally calls the
`gh` CLI (read-only), `commit` and `idcheck` call `git`.

Global options
  --profile PATH   profile file (default: env AGENT_HQ_PROFILE, else `.agent-hq/profile.toml` found upwards
                   from cwd)
  --root PATH      work root override (default: [work] root of the profile). With --root and no profile,
                   built-in defaults are used (ID prefixes B/O, no repos).

Commands
  board   <team> <ID> <column> [--line TEXT] [--slug SLUG]
          Moves the line `- [<ID>] …` in <team>/board.md to <column> (inserted under the heading, newest
          first; a line already in that column is updated in place). Creates it when missing (then --line is
          required; --slug is prepended to it). Removes duplicates of the same ID. If the ID appears with
          different slugs, pass --slug to pick one.
          Columns: Backlog, Research, Decision, Design, Ready, In Progress, Review, Done (case-insensitive
          prefix match). Refreshes Desk.md afterwards.
  next-id <team>
          Prints the next free topic ID of the team (e.g. B-014), scanning board, topics, inbox and archive.
  log     <team> <ID> TEXT [--stage S] [--blockers N] [--minutes M] [--sid UUID]
          Appends `- YYYY-MM-DD HH:MM <ID> [stage=<s> blockers=<n> min=<m>] TEXT` to
          <team>/topics/<ID>-*/timelog.md (else to <team>/timelog.md). Tags are only written when given.
          Stages: gates, reviewer, panel, ui-verifier, bot, owner, post-merge.
  summary <team> <ID> PHASE RESULT
          Appends a row to the balance table in <team>/timelog.md:
          | Date | ID | Phase | Result |  — the result gets "(elapsed …, agent …)" appended, computed from the
          first logged timestamp and the sum of `min=` tags.
  resume  <team>
          Prints the open items (all columns except Backlog and Done), truncated.
  desk
          Rewrites Desk.md (what waits on the owner: columns Decision and Review of all teams).
  metrics <team> <ID> [--pr KEY#N | owner/repo#N] [--write]
          Metrics block: blockers and rounds per stage (from the log tags only), agent time, PR created →
          merged, prod vs. test lines, change-failure signal (fix/revert PRs touching the same prod files
          within 14 days after merge). KEY resolves via [[repos]] key. Without --pr the PR URL on the board
          line is used. --write stores it in topics/<ID>-*/metrics.md or as section "## Metrics" in
          archive/<ID>-*.md.
  commit  <message> [paths...]
          Commits work-root changes if [work] git is true and the work root is inside a git repo. Stages only
          the given paths (relative to the work root, or absolute; must lie inside it) or, without paths, the
          files under the work root that changed since HEAD (incl. untracked). Never stages anything else and
          commits with `--only`, so files other sessions staged stay out.
  idcheck <repo-path|repo-key> <base>
          Scans added lines of `git diff <base>...HEAD` and the messages of `git log <base>..HEAD` with the
          profile's leak pattern (topic IDs, WP numbers, ledger / review-round wording). Exit 1 on hits.
  profile [--json]
          Prints the resolved profile, incl. the resolved stack skills per repo (base first, layers and legacy
          aliases expanded) and, for a repo path inside a checkout, "subproject <subdir> of <git top-level>".
          --json adds repos[].stack_skills (list, base first), stacks (expanded names), git_root and git_subdir;
          repos[].stack_skill is the top layer only (kept for 0.2 callers).
  doctor
          Checks the setup, one line each (✓ ok, ! warning, ✗ error): profile, work root, per repo (path, git,
          base branch, each stack skill, legacy stack aliases, gates), own loop graph, gh CLI + auth, git user, worktree dir ignored.
          Exit 1 if any ✗.
          A repo path may be a subproject folder inside a git checkout (✓ "subproject of <top>", base branch
          checked there); only a path outside any git work tree is ✗.
          Plugin skills are looked up in ~/.claude/plugins/installed_plugins.json and in the plugin folders
          listed in env AGENT_HQ_PLUGIN_DIRS (separated by the OS path separator).
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

_spec = importlib.util.spec_from_file_location("agent_hq_profile", Path(__file__).resolve().parent / "profile.py")
P = importlib.util.module_from_spec(_spec)
sys.modules.setdefault("agent_hq_profile", P)
_spec.loader.exec_module(P)  # type: ignore[union-attr]

COLUMNS = ["Backlog", "Research", "Decision", "Design", "Ready", "In Progress", "Review", "Done"]
CLOSED_COLUMNS = {"Backlog", "Done"}
TEAMS = P.TEAMS
ANY_ID = r"[A-Z][A-Z0-9]*-\d{3,}"
TS_LINE_RE = re.compile(r"^- (\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}) (" + ANY_ID + r")\b\s*(?:\[([^\]]*)\])?\s*(.*)$")
TAG_RE = re.compile(r"(\w[\w-]*)=(\S+)")
STAGES = ["gates", "reviewer", "panel", "ui-verifier", "bot", "owner", "post-merge"]
REVIEW_STAGES = ("reviewer", "panel", "ui-verifier", "bot")
CF_WINDOW_DAYS = 14


class HQError(Exception):
    pass


# ---------------------------------------------------------------- context

class Ctx:
    """Profile + work root for one invocation."""

    def __init__(self, profile, root: Path):
        self.profile = profile
        self.root = root


def make_ctx(profile_arg: Optional[str], root_arg: Optional[str], need_profile: bool = False) -> Ctx:
    try:
        prof = P.Profile.for_checkout(Path.cwd(), profile_arg)
    except P.ProfileError as e:
        raise HQError(str(e)) from e
    if prof is None:
        if need_profile or not root_arg:
            raise HQError("no .agent-hq/profile.toml found from the current folder upwards "
                          "(run the agent-hq init skill, or pass --profile / set AGENT_HQ_PROFILE)")
        prof = P.Profile.defaults(Path(root_arg))
    root = Path(root_arg).resolve() if root_arg else prof.work_root
    return Ctx(prof, root)


def team_dir(ctx: Ctx, team: str) -> Path:
    if team not in TEAMS:
        raise HQError(f"unknown team: {team} (one of: {', '.join(TEAMS)})")
    d = ctx.root / team
    if not d.is_dir():
        raise HQError(f"team folder missing: {d}")
    return d


def check_id(ctx: Ctx, team: str, tid: str) -> None:
    if not re.fullmatch(ctx.profile.id_pattern(team), tid):
        raise HQError(f"'{tid}' is not a {team} ID (expected {ctx.profile.id_prefix(team)}-NNN)")


def find_one(pattern: str) -> Optional[Path]:
    hits = sorted(glob.glob(glob.escape(os.path.dirname(pattern)) + "/" + os.path.basename(pattern)))
    if len(hits) > 1:
        print(f"warning: several matches for {pattern}, using {hits[0]}", file=sys.stderr)
    return Path(hits[0]) if hits else None


def topic_dir(tdir: Path, tid: str) -> Optional[Path]:
    return find_one(str(tdir / "topics" / f"{tid}-*"))


def archive_file(tdir: Path, tid: str) -> Optional[Path]:
    return find_one(str(tdir / "archive" / f"{tid}-*.md"))


def now() -> dt.datetime:
    return dt.datetime.now()


# ---------------------------------------------------------------- board

def resolve_column(name: str) -> str:
    key = re.sub(r"[\s_-]+", " ", name.strip().lower())
    for col in COLUMNS:
        if col.lower() == key:
            return col
    hits = [c for c in COLUMNS if c.lower().startswith(key)] if key else []
    if len(hits) == 1:
        return hits[0]
    raise HQError(f"unknown column '{name}' (one of: {', '.join(COLUMNS)})")


def heading_column(heading: str) -> str:
    """Canonical column of a board heading; `Review (Alex)` counts as Review. Unknown headings stay as they are."""
    h = heading.strip().lower()
    for col in COLUMNS:
        c = col.lower()
        if h == c or h.startswith(c + " ") or h.startswith(c + "("):
            return col
    return heading.strip()


def item_id(line: str) -> Optional[str]:
    m = re.match(r"^- \[(" + ANY_ID + r")\]", line)
    return m.group(1) if m else None


def item_slug(line: str) -> Optional[str]:
    m = re.match(r"^- \[" + ANY_ID + r"\]\s+([^\s·—]+)", line)
    return m.group(1) if m else None


def parse_board(text: str) -> dict[str, list[str]]:
    """{column: [item lines]} in file order (unknown headings kept too)."""
    cols: dict[str, list[str]] = {}
    current = None
    for line in text.splitlines():
        h = re.match(r"^## (.+?)\s*$", line)
        if h:
            current = heading_column(h.group(1))
            cols.setdefault(current, [])
        elif current and item_id(line):
            cols[current].append(line)
    return cols


def normalize_item(tid: str, text: str, slug: Optional[str] = None) -> str:
    """`- [<ID>] <slug> — <text>`; the slug is prepended when given and the text does not start with it."""
    text = text.strip()
    if text.startswith("- "):
        text = text[2:]
    if text.startswith(f"[{tid}]"):
        text = text[len(tid) + 2:].strip()
    if slug and not re.match(re.escape(slug) + r"(?=$|[\s·—])", text):
        text = f"{slug} — {text}" if text else slug
    return f"- [{tid}] {text}"


def move_item(text: str, tid: str, column: str, new_line: Optional[str] = None,
              slug: Optional[str] = None) -> tuple[str, list[str]]:
    """Move/create the item; returns (new_text, notes)."""
    column = resolve_column(column)
    lines = text.splitlines()
    heading_idx: dict[str, int] = {}
    current = None
    owner = []  # column per line
    for i, line in enumerate(lines):
        h = re.match(r"^## (.+?)\s*$", line)
        if h:
            current = heading_column(h.group(1))
            heading_idx.setdefault(current, i)
        owner.append(current)
    if column not in heading_idx:
        raise HQError(f"board has no heading '## {column}'")

    matches = [i for i, l in enumerate(lines) if item_id(l) == tid]
    if slug:
        matches = [i for i in matches if item_slug(lines[i]) == slug]
    slugs = {item_slug(lines[i]) for i in matches}
    if len(slugs) > 1:
        detail = "; ".join(f"{owner[i]}: {item_slug(lines[i])}" for i in matches)
        raise HQError(f"{tid} has different slugs ({detail}) — pass --slug")

    notes = []
    in_target = [i for i in matches if owner[i] == column]
    if new_line is not None:
        final = normalize_item(tid, new_line, slug)
    elif matches:
        final = lines[(in_target or matches)[0]]
    else:
        raise HQError(f"{tid} is not on the board — pass --line to create it")
    if len(matches) > 1:
        notes.append(f"removed {len(matches) - 1} duplicate(s) of {tid}")
    if not matches:
        notes.append(f"created {tid}")

    anchor = in_target[0] if in_target else None
    drop = set(matches)
    out = []
    for i, line in enumerate(lines):
        if i == anchor:
            out.append(final)
            continue
        if i in drop:
            continue
        out.append(line)
        if anchor is None and i == heading_idx[column]:
            out.append(final)
    notes.append(f"{tid} -> {column}")
    return "\n".join(out) + ("\n" if text.endswith("\n") else ""), notes


def cmd_board(ctx: Ctx, a) -> None:
    check_id(ctx, a.team, a.id)
    path = team_dir(ctx, a.team) / "board.md"
    if not path.exists():
        raise HQError(f"{path} missing")
    text, notes = move_item(path.read_text(encoding="utf-8"), a.id, a.column, a.line, a.slug)
    path.write_text(text, encoding="utf-8")
    write_desk(ctx)
    print("; ".join(notes))


def open_items(text: str, width: int = 140) -> list[str]:
    out = []
    for col, items in parse_board(text).items():
        if col in CLOSED_COLUMNS or not items:
            continue
        out.append(f"{col}:")
        for it in items:
            s = it[2:]
            out.append("  " + (s if len(s) <= width else s[: width - 1] + "…"))
    return out


def cmd_resume(ctx: Ctx, a) -> None:
    path = team_dir(ctx, a.team) / "board.md"
    lines = open_items(path.read_text(encoding="utf-8"), a.width) if path.exists() else []
    print("\n".join(lines) if lines else "(no open topics)")


def next_id(ctx: Ctx, team: str) -> str:
    tdir = team_dir(ctx, team)
    prefix = ctx.profile.id_prefix(team)
    pat = re.compile(r"\b" + re.escape(prefix) + r"-(\d{3,})\b")
    nums = [0]
    for sub in ("topics", "archive", "inbox"):
        d = tdir / sub
        if d.is_dir():
            nums += [int(m.group(1)) for p in d.iterdir() for m in [pat.match(p.name)] if m]
    for f in ("board.md", "timelog.md"):
        fp = tdir / f
        if fp.exists():
            nums += [int(m.group(1)) for m in pat.finditer(fp.read_text(encoding="utf-8"))]
    return f"{prefix}-{max(nums) + 1:03d}"


def cmd_next_id(ctx: Ctx, a) -> None:
    print(next_id(ctx, a.team))


# ---------------------------------------------------------------- desk

DESK_COLUMNS = {"Decision": "Decision needed", "Review": "Review / approval"}
DESK_DOCS = ("decision-round.md", "design.md", "draft.md", "research.md", "brief.md")


def topic_link(root: Path, team: str, line: str) -> str:
    """Markdown link to the topic's main note, else empty."""
    tid, slug = item_id(line), item_slug(line)
    td = root / team / "topics" / f"{tid}-{slug}"
    for doc in DESK_DOCS:
        if (td / doc).exists():
            target = f"{team}/topics/{td.name}/{doc}"
            return f" · [{doc[:-3]}]({target})"
    return ""


def desk_text(root: Path, owner: str, stamp: str) -> str:
    head = ["---", "type: work-desk", "generated: hq.py desk", "---", "", "# Desk", "",
            f"Waiting on {owner}, generated from the boards ({stamp}). Do not edit by hand.", ""]
    out = list(head)
    total = 0
    for col, label in DESK_COLUMNS.items():
        rows = []
        for team in TEAMS:
            board = root / team / "board.md"
            if not board.exists():
                continue
            for it in parse_board(board.read_text(encoding="utf-8")).get(col, []):
                rows.append(f"- **{team}** {it[2:]}{topic_link(root, team, it)}")
        total += len(rows)
        out += [f"## {label} ({len(rows)})", ""] + (rows or ["- nothing"]) + [""]
    if total == 0:
        out = head + ["Nothing open."]
    return "\n".join(out).rstrip("\n") + "\n"


def write_desk(ctx: Ctx) -> Path:
    path = ctx.root / "Desk.md"
    path.write_text(desk_text(ctx.root, ctx.profile.owner, now().strftime("%Y-%m-%d %H:%M")), encoding="utf-8")
    return path


def cmd_desk(ctx: Ctx, a) -> None:
    if not ctx.root.is_dir():
        raise HQError(f"work root missing: {ctx.root}")
    print(f"-> {write_desk(ctx)}")


# ---------------------------------------------------------------- timelog

def append_line(path: Path, line: str, header: Optional[str] = None) -> None:
    new = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = "" if new else path.read_text(encoding="utf-8")
    with path.open("a", encoding="utf-8") as f:
        if new and header:
            f.write(header)
        elif existing and not existing.endswith("\n"):
            f.write("\n")
        f.write(line.rstrip("\n") + "\n")


def format_tags(stage: Optional[str], blockers: Optional[int], minutes: Optional[float],
                sid: Optional[str]) -> str:
    tags = []
    if stage is not None:
        tags.append(f"stage={stage}")
    if blockers is not None:
        tags.append(f"blockers={blockers}")
    if minutes is not None:
        tags.append(f"min={minutes:g}")
    if sid:
        tags.append(f"sid={sid}")
    return f"[{' '.join(tags)}] " if tags else ""


def cmd_log(ctx: Ctx, a) -> None:
    check_id(ctx, a.team, a.id)
    if a.stage is not None and a.stage not in STAGES:
        raise HQError(f"unknown stage '{a.stage}' (one of: {', '.join(STAGES)})")
    if a.blockers is not None and a.blockers < 0:
        raise HQError("--blockers must be >= 0")
    if a.minutes is not None and a.minutes < 0:
        raise HQError("--minutes must be >= 0")
    if a.sid and not re.fullmatch(r"[0-9a-fA-F-]{4,36}", a.sid):
        raise HQError("--sid must be a session UUID (or prefix)")
    tdir = team_dir(ctx, a.team)
    td = topic_dir(tdir, a.id)
    stamp = now().strftime("%Y-%m-%d %H:%M")
    text = " ".join(a.text).strip()
    line = f"- {stamp} {a.id} {format_tags(a.stage, a.blockers, a.minutes, a.sid)}{text}".rstrip()
    if td:
        target = td / "timelog.md"
        append_line(target, line, header=f"# Timelog — {td.name}\n\n")
    else:
        target = tdir / "timelog.md"
        append_line(target, line)
    print(f"-> {target}")


class Entry:
    def __init__(self, when: dt.datetime, tid: str, tags: dict[str, str], text: str):
        self.when, self.tid, self.tags, self.text = when, tid, tags, text

    @property
    def stage(self) -> Optional[str]:
        return self.tags.get("stage")

    @property
    def blockers(self) -> int:
        try:
            return int(self.tags.get("blockers", "0"))
        except ValueError:
            return 0

    @property
    def minutes(self) -> Optional[float]:
        try:
            return float(self.tags["min"]) if "min" in self.tags else None
        except ValueError:
            return None


def parse_entry(line: str) -> Optional[Entry]:
    m = TS_LINE_RE.match(line)
    if not m:
        return None
    when = dt.datetime.strptime(f"{m.group(1)} {m.group(2)}", "%Y-%m-%d %H:%M")
    tags = dict(TAG_RE.findall(m.group(4) or ""))
    return Entry(when, m.group(3), tags, m.group(5))


def topic_entries(tdir: Path, tid: str) -> tuple[list[Entry], Path]:
    """Timelog entries of a topic: topic timelog first, else team timelog."""
    td = topic_dir(tdir, tid)
    src = td / "timelog.md" if td and (td / "timelog.md").exists() else tdir / "timelog.md"
    out = []
    if src.exists():
        for line in src.read_text(encoding="utf-8").splitlines():
            e = parse_entry(line)
            if e and e.tid == tid:
                out.append(e)
    return out, src


def agent_minutes(entries: list[Entry]) -> Optional[float]:
    vals = [e.minutes for e in entries if e.minutes is not None]
    return sum(vals) if vals else None


def fmt_minutes(mins: Optional[float]) -> str:
    if mins is None:
        return "—"
    mins = round(mins)
    h, m = divmod(mins, 60)
    return f"{h}h {m}m" if h else f"{m}m"


def summary_row(tid: str, phase: str, result: str, entries: list[Entry], end: dt.datetime) -> str:
    """Balance row `| Date | ID | Phase | Result |`; elapsed time and agent minutes are appended to the result."""
    facts = []
    if entries:
        start = min(e.when for e in entries)
        facts.append(f"elapsed {fmt_minutes((end - start).total_seconds() / 60)} since {start:%Y-%m-%d %H:%M}")
    mins = agent_minutes(entries)
    if mins is not None:
        facts.append(f"agent {fmt_minutes(mins)}")
    text = result + (f" ({', '.join(facts)})" if facts else "")
    cells = [end.strftime("%Y-%m-%d"), tid, phase, text]
    return "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |"


SUMMARY_HEADER = "| Date | ID | Phase | Result |\n|---|---|---|---|\n"


def cmd_summary(ctx: Ctx, a) -> None:
    check_id(ctx, a.team, a.id)
    tdir = team_dir(ctx, a.team)
    entries, _ = topic_entries(tdir, a.id)
    row = summary_row(a.id, a.phase, a.result, entries, now())
    tl = tdir / "timelog.md"
    has_header = tl.exists() and "| Date | ID | Phase | Result |" in tl.read_text(encoding="utf-8")
    append_line(tl, row if has_header else SUMMARY_HEADER + row, header=f"# Timelog — {a.team}\n\n")
    print(row)


# ---------------------------------------------------------------- metrics: tags

def stage_stats(entries: list[Entry]) -> dict[str, dict[str, int]]:
    """Per stage: blockers = sum of `blockers=`, rounds = number of entries tagged with that stage."""
    stats = {s: {"blockers": 0, "rounds": 0} for s in STAGES}
    for e in entries:
        if e.stage in stats:
            stats[e.stage]["rounds"] += 1
            stats[e.stage]["blockers"] += e.blockers
    return stats


def balance_rows(timelog_text: str, tid: str) -> list[str]:
    """`Phase: Result` of the topic's rows in the `| Date | ID | Phase | Result |` table."""
    out = []
    for line in timelog_text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 4 and cells[1] == tid:
            out.append(f"{cells[2]}: {cells[3]}")
    return out


# ---------------------------------------------------------------- metrics: GitHub (read-only)

def parse_pr(spec: str, profile) -> tuple[str, int]:
    m = re.match(r"^(?:https://github\.com/)?([\w.-]+(?:/[\w.-]+)?)(?:#|/pull/)(\d+)$", spec.strip())
    if not m:
        raise HQError(f"cannot parse PR '{spec}' (KEY#N with a [[repos]] key, owner/repo#N or a PR URL)")
    repo, nr = m.group(1), int(m.group(2))
    if "/" not in repo:
        r = profile.repo(repo)
        if r and r.get("github"):
            repo = r["github"]
        elif r:
            raise HQError(f"repo '{repo}' has no github = \"owner/repo\" in the profile")
        elif profile.org:
            repo = f"{profile.org}/{repo}"
        else:
            raise HQError(f"'{repo}' is no [[repos]] key and [github] org is not set; use owner/repo#N")
    return repo, nr


def pr_from_board(text: str, tid: str) -> Optional[str]:
    for line in text.splitlines():
        if item_id(line) == tid:
            m = re.search(r"github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)", line)
            if m:
                return f"{m.group(1)}#{m.group(2)}"
    return None


def gh_json(args: list[str]):
    try:
        res = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=120)
    except FileNotFoundError as e:
        raise HQError("gh CLI not found") from e
    if res.returncode != 0:
        raise HQError(f"gh {' '.join(args[:3])}…: {res.stderr.strip()[:200]}")
    out = res.stdout.strip()
    if not out:
        return None
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        # --paginate concatenates arrays: "][" boundaries
        return json.loads("[" + re.sub(r"\]\s*\[", ",", out)[1:-1] + "]")


TEST_DIR_RE = re.compile(r"(^|/)(tests?|__tests__|__mocks__|__snapshots__|spec|e2e|cypress|playwright|fixtures)/")
TEST_FILE_RE = re.compile(r"\.(test|spec|cy|e2e)\.[cm]?[jt]sx?$|(^|/)test_[^/]*\.py$|_test\.py$|(^|/)conftest\.py$")
DOCS_RE = re.compile(r"\.(md|mdx|rst|txt|adoc)$|^(docs?|specs)/")


def file_kind(path: str) -> str:
    """test | docs | prod — generic for JS/TS and Python layouts."""
    p = path.lower()
    if TEST_DIR_RE.search(p) or TEST_FILE_RE.search(p):
        return "test"
    if DOCS_RE.search(p):
        return "docs"
    return "prod"


def line_split(files: list[dict]) -> dict[str, dict[str, int]]:
    out = {k: {"files": 0, "add": 0, "del": 0} for k in ("prod", "test", "docs")}
    for f in files:
        k = file_kind(f.get("filename") or f.get("path") or "")
        out[k]["files"] += 1
        out[k]["add"] += f.get("additions", 0)
        out[k]["del"] += f.get("deletions", 0)
    return out


FAILURE_TITLE_RE = re.compile(r"^\s*(fix|revert)\b|\brevert\b", re.I)


def iso(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def change_failures(repo: str, nr: int, merged_at: str, prod_files: set[str]) -> tuple[list[str], str]:
    start = iso(merged_at)
    end = start + dt.timedelta(days=CF_WINDOW_DAYS)
    search = f"merged:{start.date().isoformat()}..{end.date().isoformat()}"
    prs = gh_json(["pr", "list", "-R", repo, "--state", "merged", "--search", search,
                   "--limit", "300", "--json", "number,title,mergedAt,files"]) or []
    hits = []
    for p in prs:
        if p["number"] == nr or not FAILURE_TITLE_RE.search(p["title"]) or iso(p["mergedAt"]) <= start:
            continue
        overlap = prod_files & {f["path"] for f in p.get("files", [])}
        if overlap:
            sample = ", ".join(sorted(overlap)[:3]) + (" …" if len(overlap) > 3 else "")
            hits.append(f"#{p['number']} {p['title']} ({len(overlap)} files: {sample})")
    status = "closed" if dt.datetime.now(dt.timezone.utc) >= end else f"open until {end.date().isoformat()}"
    return hits, status


def pr_metrics(spec: str, profile) -> list[str]:
    repo, nr = parse_pr(spec, profile)
    pr = gh_json(["api", f"repos/{repo}/pulls/{nr}"])
    files = gh_json(["api", "--paginate", f"repos/{repo}/pulls/{nr}/files?per_page=100"]) or []
    out = [f"- PR: [{repo}#{nr}](https://github.com/{repo}/pull/{nr}) — {pr['title']}"]
    created, merged = pr.get("created_at"), pr.get("merged_at")
    if merged:
        hours = (iso(merged) - iso(created)).total_seconds() / 3600
        out.append(f"- PR created -> merged: {hours:.1f} h ({created[:16]}Z -> {merged[:16]}Z)")
    else:
        out.append(f"- PR created {created[:16]}Z, not merged (state {pr.get('state')})")
    split = line_split(files)
    out.append(f"- Lines total: +{pr.get('additions', 0)}/-{pr.get('deletions', 0)} "
               f"in {pr.get('changed_files', len(files))} files")
    for k, label in (("prod", "Prod"), ("test", "Test"), ("docs", "Docs")):
        s = split[k]
        out.append(f"  - {label}: +{s['add']}/-{s['del']} ({s['files']} files)")
    prod_add = split["prod"]["add"]
    if prod_add:
        out.append(f"  - Test:prod (additions) = {split['test']['add'] / prod_add:.2f}")
    if merged:
        prod_files = {f["filename"] for f in files if file_kind(f["filename"]) == "prod"}
        hits, status = change_failures(repo, nr, merged, prod_files)
        out.append(f"- Change-failure signal ({CF_WINDOW_DAYS} days after merge, window {status}): "
                   + (f"{len(hits)} hit(s)" if hits else "no fix/revert PRs on the same prod files"))
        out += [f"  - {h}" for h in hits]
    return out


# ---------------------------------------------------------------- metrics: assemble

def build_metrics(ctx: Ctx, team: str, tid: str, pr_spec: Optional[str]) -> str:
    tdir = team_dir(ctx, team)
    entries, src = topic_entries(tdir, tid)
    stats = stage_stats(entries)
    tagged = sum(1 for e in entries if e.stage)
    rel = os.path.relpath(src, ctx.root)
    out = [f"## Metrics {tid}", "",
           f"_Generated {now().strftime('%Y-%m-%d %H:%M')} by `hq.py metrics` · source: `{rel}` "
           f"({len(entries)} entries, {tagged} with a stage tag)_", "",
           "| Stage | Blockers | Rounds |", "|---|---|---|"]
    for s in STAGES:
        out.append(f"| {s} | {stats[s]['blockers']} | {stats[s]['rounds']} |")
    total_b = sum(v["blockers"] for v in stats.values())
    review_rounds = sum(stats[s]["rounds"] for s in REVIEW_STAGES)
    out += ["", f"- Blockers total: {total_b} · review rounds ({'+'.join(REVIEW_STAGES)}): {review_rounds}"]
    out.append(f"- Agent time from `min=` tags: {fmt_minutes(agent_minutes(entries))}")
    tl = tdir / "timelog.md"
    bal = balance_rows(tl.read_text(encoding="utf-8"), tid) if tl.exists() else []
    if bal:
        out.append("- Balance table: " + " · ".join(bal))
    if entries:
        out.append(f"- First/last entry: {entries[0].when:%Y-%m-%d %H:%M} -> {entries[-1].when:%Y-%m-%d %H:%M}")
    if not pr_spec:
        board = tdir / "board.md"
        pr_spec = pr_from_board(board.read_text(encoding="utf-8"), tid) if board.exists() else None
    if pr_spec:
        try:
            out += pr_metrics(pr_spec, ctx.profile)
        except HQError as e:
            out.append(f"- PR metrics unavailable: {e}")
    else:
        out.append("- PR: none given or found on the board (`--pr KEY#N`)")
    return "\n".join(out) + "\n"


def write_metrics(ctx: Ctx, team: str, tid: str, block: str) -> Path:
    tdir = team_dir(ctx, team)
    td = topic_dir(tdir, tid)
    if td:
        target = td / "metrics.md"
        target.write_text(block, encoding="utf-8")
        return target
    arch = archive_file(tdir, tid)
    if not arch:
        raise HQError(f"neither topics/{tid}-* nor archive/{tid}-*.md exists")
    text = arch.read_text(encoding="utf-8")
    pattern = re.compile(r"^## Metrics\b.*?(?=^## |\Z)", re.S | re.M)
    if pattern.search(text):
        text = pattern.sub(lambda _: block + "\n", text, count=1)
    else:
        text = text.rstrip("\n") + "\n\n" + block
    arch.write_text(text.rstrip("\n") + "\n", encoding="utf-8")
    return arch


def cmd_metrics(ctx: Ctx, a) -> None:
    check_id(ctx, a.team, a.id)
    block = build_metrics(ctx, a.team, a.id, a.pr)
    print(block)
    if a.write:
        print(f"-> {write_metrics(ctx, a.team, a.id, block)}", file=sys.stderr)


# ---------------------------------------------------------------- git helpers

def git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    try:
        res = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, timeout=120)
    except FileNotFoundError as e:
        raise HQError("git not found") from e
    if check and res.returncode != 0:
        raise HQError(f"git {' '.join(args[:2])}: {res.stderr.strip()[:300]}")
    return res


# ---------------------------------------------------------------- commit

def changed_paths(top: Path, root: Path) -> list[str]:
    """Repo-relative paths under `root` that differ from HEAD (incl. untracked, deletions, renames)."""
    res = git(top, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--", str(root))
    parts = res.stdout.split("\0")
    out, i = [], 0
    while i < len(parts):
        entry = parts[i]
        i += 1
        if len(entry) < 4:
            continue
        status, path = entry[:2], entry[3:]
        out.append(path)
        if "R" in status or "C" in status:  # -z: the source path follows as its own field
            if i < len(parts) and parts[i]:
                out.append(parts[i])
            i += 1
    return sorted(set(out))


def commit_work(ctx: Ctx, message: str, paths: list[str]) -> str:
    if not ctx.profile.work_git:
        return "skipped: [work] git is false"
    root = ctx.root
    if not root.is_dir():
        raise HQError(f"work root missing: {root}")
    res = git(root, "rev-parse", "--show-toplevel", check=False)
    if res.returncode != 0:
        return f"skipped: {root} is not inside a git repository"
    top = Path(res.stdout.strip()).resolve()
    if paths:
        rels = []
        for p in paths:
            q = Path(p).expanduser()
            q = q if q.is_absolute() else root / q
            q = Path(os.path.normpath(q))
            rq = q.resolve() if q.exists() else Path(os.path.normpath(q.parent.resolve() / q.name))
            if rq != root and root not in rq.parents:
                raise HQError(f"{p} is outside the work root {root}")
            rels.append(os.path.relpath(rq, top))
        changed = set(changed_paths(top, root))
        # a given directory stands for the changed files below it
        targets = sorted({c for c in changed for r in rels
                          if c == r or r == "." or c.startswith(r.rstrip("/") + "/")})
    else:
        targets = changed_paths(top, root)
    if not targets:
        return "nothing to commit"
    git(top, "add", "--all", "--", *targets)
    git(top, "commit", "--quiet", "-m", message, "--only", "--", *targets)
    sha = git(top, "rev-parse", "--short", "HEAD").stdout.strip()
    return f"committed {len(targets)} file(s) as {sha}"


def cmd_commit(ctx: Ctx, a) -> None:
    if not a.message.strip():
        raise HQError("commit message is empty")
    print(commit_work(ctx, a.message, a.paths))


# ---------------------------------------------------------------- idcheck

def idcheck(repo: Path, base: str, pattern: re.Pattern) -> list[str]:
    if git(repo, "rev-parse", "--git-dir", check=False).returncode != 0:
        raise HQError(f"{repo} is not a git repository")
    if git(repo, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}", check=False).returncode != 0:
        raise HQError(f"unknown base '{base}' in {repo}")
    hits = []
    diff = git(repo, "diff", "--no-color", "--no-ext-diff", "-U0", f"{base}...HEAD").stdout
    current, lineno = "?", 0
    for line in diff.splitlines():
        if line.startswith("+++ "):
            current = line[6:] if line.startswith("+++ b/") else line[4:]
            continue
        h = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)", line)
        if h:
            lineno = int(h.group(1))
            continue
        if line.startswith("+"):
            for m in pattern.finditer(line[1:]):
                hits.append(f"diff {current}:{lineno}: '{m.group(0)}' in: {line[1:].strip()[:160]}")
            lineno += 1
    log = git(repo, "log", "--format=%h%x00%B%x1e", f"{base}..HEAD").stdout
    for rec in log.split("\x1e"):
        rec = rec.strip("\n")
        if not rec or "\x00" not in rec:
            continue
        sha, body = rec.split("\x00", 1)
        for text in body.splitlines():
            for m in pattern.finditer(text):
                hits.append(f"commit {sha}: '{m.group(0)}' in: {text.strip()[:160]}")
    return hits


def cmd_idcheck(ctx: Ctx, a) -> int:
    repo = Path(a.repo).expanduser()
    if not repo.is_dir():
        rp = ctx.profile.repo_path(a.repo)
        if rp is None:
            raise HQError(f"{a.repo} is neither a folder nor a [[repos]] key")
        repo = rp
    hits = idcheck(repo.resolve(), a.base, ctx.profile.leak_regex())
    if hits:
        print(f"{len(hits)} leaked process ID(s)/wording — remove them before pushing "
              "(commit messages: new commit or ask the owner; no history rewrite without approval):")
        print("\n".join(hits))
        return 1
    print("idcheck: clean")
    return 0


# ---------------------------------------------------------------- profile

def cmd_profile(ctx: Ctx, a) -> None:
    prof = ctx.profile
    if a.json:
        data = prof.to_json()
        data["_resolved"]["work_root"] = str(ctx.root)
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return
    d = prof.data
    lines = [
        f"profile:        {prof.path}",
        f"project:        {prof.name} — {d['project']['context']}".rstrip(" —"),
        f"owner:          {prof.owner} (chat {d['project']['chat_language']}, PR {d['project']['pr_language']})",
        f"work root:      {ctx.root} (git commits: {'on' if prof.work_git else 'off'})",
        f"ids:            " + ", ".join(f"{t}={p}" for t, p in prof.id_prefixes().items()),
        f"github org:     {prof.org or '—'}",
    ]
    for r in prof.repos:
        path = prof.resolve_path(r["path"])
        top, sub = prof.git_location(r)
        where = " · not in a git repo" if top is None else (f" · subproject {sub} of {top}" if sub else "")
        lines.append(f"repo {r['key']:<9} {path}{where} · {r['github'] or '—'} · base {r['base']}"
                     f" · stack {P.stack_label(r)}"
                     f" · skills {', '.join(prof.stack_skills(r)) or '— (gates in learnings.md)'}")
    lines += [
        f"worktrees:      {prof.resolve_path(d['worktree']['dir'])}",
        f"protected ports: {', '.join(map(str, d['devserver']['protected_ports'])) or '—'}",
        f"ui check:       {'on' if d['ui_check']['enabled'] else 'off'} (design source {d['ui_check']['design_source']})",
        "gates:          " + (", ".join(
            g["name"] + (f" [{g['repo']}]" if g["repo"] else "") + (" (handoff)" if g["when"] == "handoff" else "")
            + (" (report)" if g["mode"] == "report" else "") for g in d["gates"])
            or "— (stack skills' section Gates, run by hand)") + f" · enforce {prof.enforce}",
        f"review bots:    {', '.join(b['name'] for b in d['review_bots']) or '—'}",
        f"review:         max {d['review']['max_rounds']} rounds; contract pairs: "
        + ("; ".join(d['review']['contract_pairs']) or "—"),
        f"read brake:     {prof.read_max_lines} lines for {', '.join(prof.read_only_roles)}",
        f"limits:         {d['limits']['max_parallel_agents']} parallel agents, restart at "
        f"{d['limits']['context_restart_pct']}% context",
        "ask first:      " + "; ".join(prof.external_effects),
        "standing ok:    " + ("; ".join(d['external_effects']['standing_approvals']) or "—"),
    ]
    if d["models"]:
        lines.append("models:         " + ", ".join(f"{k}={v}" for k, v in d["models"].items()))
    print("\n".join(lines))


# ---------------------------------------------------------------- doctor

OK, WARN, FAIL = "✓", "!", "✗"
ENV_PLUGIN_DIRS = "AGENT_HQ_PLUGIN_DIRS"
MARKETPLACE = "agent-hq"


class Doctor:
    def __init__(self):
        self.lines: list[tuple[str, str]] = []

    def add(self, mark: str, text: str) -> None:
        self.lines.append((mark, text))

    @property
    def failed(self) -> bool:
        return any(m == FAIL for m, _ in self.lines)

    def report(self) -> str:
        out = [f"{m} {t}" for m, t in self.lines]
        errors = sum(m == FAIL for m, _ in self.lines)
        warns = sum(m == WARN for m, _ in self.lines)
        out.append(f"doctor: {errors} error(s), {warns} warning(s)")
        return "\n".join(out)


def _run(cmd: list[str], cwd: Optional[Path] = None, timeout: int = 30) -> Optional[subprocess.CompletedProcess]:
    try:
        return subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _is_under(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def installed_plugin_entries(name: str) -> list[dict]:
    """Entries of plugin `name` (any marketplace) in ~/.claude/plugins/installed_plugins.json."""
    f = Path.home() / ".claude" / "plugins" / "installed_plugins.json"
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    plugins = data.get("plugins", {}) if isinstance(data, dict) else {}
    out = []
    for key, entries in plugins.items():
        if key.split("@", 1)[0] != name:
            continue
        for e in entries if isinstance(entries, list) else [entries]:
            if isinstance(e, dict):
                out.append(e)
    return out


def plugin_dir_has(name: str, skill: str) -> Optional[Path]:
    """A folder from AGENT_HQ_PLUGIN_DIRS that is plugin `name` (or holds it as a subfolder) and has the skill."""
    for d in filter(None, os.environ.get(ENV_PLUGIN_DIRS, "").split(os.pathsep)):
        base = Path(d).expanduser()
        for cand in (base, base / name):
            manifest = cand / ".claude-plugin" / "plugin.json"
            try:
                pname = json.loads(manifest.read_text(encoding="utf-8")).get("name")
            except (OSError, ValueError, AttributeError):
                continue
            if pname == name and (cand / "skills" / skill / "SKILL.md").is_file():
                return cand
    return None


def check_plugin_skill(skill: str, project_root: Path) -> tuple[str, str]:
    plugin, _, sk = skill.partition(":")
    found = plugin_dir_has(plugin, sk)
    if found:
        return OK, f"{skill} (plugin dir {found})"
    entries = installed_plugin_entries(plugin)
    active = [e for e in entries if e.get("scope") in (None, "user", "managed") or not e.get("projectPath")
              or _is_under(project_root, Path(e["projectPath"]).expanduser().resolve())]
    market = MARKETPLACE if skill in P.BUILTIN_STACK_SKILLS.values() else "<marketplace>"
    install = f"claude plugin install {plugin}@{market} --scope project"
    if active:
        return OK, f"{skill} (plugin {plugin} installed)"
    if entries:
        return WARN, f"{skill}: plugin {plugin} is installed only for other projects — {install}"
    return WARN, f"{skill}: plugin {plugin} not installed — {install}"


def check_stack_skill(prof, repo: dict, entry: dict) -> tuple[str, str]:
    """One resolved stack skill of a repo (an entry of P.resolve_stack_skills)."""
    skill, kind = entry["skill"], entry["kind"]
    if ":" in skill:
        return check_plugin_skill(skill, prof.project_root)
    local = P.local_skill_file(prof.project_root, skill)
    if local.is_file():
        return OK, f"{skill} ({local.relative_to(prof.project_root)})"
    user = P.local_skill_file(Path.home(), skill)
    if user.is_file():
        return OK, f"{skill} (user skill {user})"
    hint = f"/agent-hq:new-stack {entry['stack']} {repo['key']}" if kind == "local" \
        else f"create .claude/skills/{skill}/SKILL.md"
    return FAIL, f"{skill}: {local.relative_to(prof.project_root)} missing — run {hint}"


def check_stack_skills(prof, repo: dict) -> list[tuple[str, str]]:
    """Doctor lines for a repo's stacks: legacy-alias warnings, then one line per resolved skill (base first)."""
    res = P.resolve_stack_skills(repo)
    out = []
    for alias, new in res["legacy"].items():
        out.append((WARN, f"legacy alias '{alias}' (removed in {P.LEGACY_REMOVED_IN}) — set stack = \"{new}\""
                          f" (loads {', '.join(P.expand_stacks([new]))})"))
    if res["kind"] == "none":
        return out + [(WARN, "no stack skill — gates must be in .agent-hq/learnings.md")]
    return out + [check_stack_skill(prof, repo, e) for e in res["entries"]]


def doctor_repo(doc: Doctor, prof, repo: dict) -> None:
    key = repo["key"]
    path = prof.resolve_path(repo["path"])
    top, sub = prof.git_location(repo) if path.is_dir() else (None, None)
    if not path.is_dir():
        doc.add(FAIL, f"repo {key}: path {path} missing")
    elif top is None:
        doc.add(FAIL, f"repo {key}: {path} is not inside a git repository")
    else:
        base = repo["base"]
        where = f"{path} (subproject of {top})" if sub else str(path)
        refs = (f"refs/heads/{base}", f"refs/remotes/origin/{base}")
        if any(git(top, "rev-parse", "--verify", "--quiet", ref, check=False).returncode == 0 for ref in refs):
            doc.add(OK, f"repo {key}: {where} (base {base})")
        else:
            doc.add(FAIL, f"repo {key}: {where}: base branch '{base}' found neither locally nor as origin/{base} "
                          f"— fix [[repos]] base or run git fetch")
    for mark, text in check_stack_skills(prof, repo):
        doc.add(mark, f"repo {key}: stack {P.stack_label(repo)} → {text}")


def doctor_tools(doc: Doctor, cwd: Optional[Path]) -> None:
    if not shutil.which("gh"):
        doc.add(WARN, "gh CLI not on PATH — metrics, PRs and CI lookups need it")
    else:
        res = _run(["gh", "auth", "status"])
        if res is not None and res.returncode == 0:
            doc.add(OK, "gh CLI authenticated")
        else:
            doc.add(WARN, "gh auth status failed — run gh auth login")
    if not shutil.which("git"):
        doc.add(FAIL, "git not on PATH")
        return
    missing = []
    for k in ("user.name", "user.email"):
        res = _run(["git", "config", "--get", k], cwd=cwd if cwd and cwd.is_dir() else None)
        if res is None or res.returncode != 0 or not res.stdout.strip():
            missing.append(k)
    if missing:
        doc.add(WARN, f"git {' and '.join(missing)} not configured — git config --global {missing[0]} …")
    else:
        doc.add(OK, "git user configured")


def doctor_worktree_ignored(doc: Doctor, prof) -> None:
    wt = prof.resolve_path(prof.data["worktree"]["dir"])
    res = git(prof.project_root, "rev-parse", "--show-toplevel", check=False) if prof.project_root.is_dir() else None
    if res is None or res.returncode != 0:
        doc.add(OK, f"worktree dir {wt}: project root is not a git repo, nothing to ignore")
        return
    top = Path(res.stdout.strip()).resolve()
    if not _is_under(wt, top):
        doc.add(OK, f"worktree dir {wt}: outside the project git repo")
        return
    probe = os.path.relpath(wt / ".agent-hq-probe", top)
    if git(top, "check-ignore", "-q", probe, check=False).returncode == 0:
        doc.add(OK, f"worktree dir {wt} is git-ignored")
    else:
        rel = os.path.relpath(wt, top)
        res = git(top, "rev-parse", "--path-format=absolute", "--git-path", "info/exclude", check=False)
        exclude = res.stdout.strip() if res.returncode == 0 and res.stdout.strip() else ".git/info/exclude"
        doc.add(WARN, f"worktree dir {rel}/ is not git-ignored — add '{rel}/' to {exclude} (local only, "
                      f"recommended) or to {top / '.gitignore'} (shared)")


def doctor_work_git(doc: Doctor, prof, root: Path) -> None:
    """With [work] git = true the notes need a repo that tracks them: either their own repo (the work root is its
    top, excluded from the product repo) or the product repo, which then must not ignore the work root."""
    if not prof.work_git:
        doc.add(OK, "work root git commits off ([work] git = false)")
        return
    if not root.is_dir():
        return
    res = git(root, "rev-parse", "--show-toplevel", check=False)
    if res.returncode != 0:
        doc.add(FAIL, f"[work] git is true but work root {root} is not inside a git repository — "
                      f"git init the work root (git -C {root} init -b main, then commit the skeleton) "
                      "or set [work] git = false")
        return
    top = Path(res.stdout.strip()).resolve()
    if top == root.resolve():
        doc.add(OK, f"work root {root} is its own git repository")
        return
    probe = os.path.relpath(root / ".agent-hq-probe", top)
    if git(top, "check-ignore", "-q", probe, check=False).returncode == 0:
        doc.add(FAIL, f"[work] git is true but work root {root} is git-ignored in {top} — notes commits would "
                      f"fail or land nowhere: git init the work root (git -C {root} init -b main, own repo, "
                      f"keep it excluded) or un-ignore it in {top} to track the notes there")
    else:
        doc.add(OK, f"work root {root} is tracked in the git repository {top}")


def doctor_gates(doc: Doctor, prof) -> None:
    """[[gates]], the old extra_gates and the project's own loop graph."""
    gates = prof.data["gates"]
    if prof.data["review"]["extra_gates"]:
        doc.add(WARN, "[review] extra_gates is run by hand only and never enforced — move each command to a [[gates]] "
                      "entry (/agent-hq:add-gate)")
    for r in prof.repos:
        names = [g["name"] for g in gates if g["repo"] in ("", r["key"])]
        if names:
            doc.add(OK, f"repo {r['key']}: gates {', '.join(names)} (enforce {prof.enforce})")
        else:
            doc.add(WARN, f"repo {r['key']}: no [[gates]], pushes are not checked — /agent-hq:add-gate proposes some")
    if prof.enforce == "off" and gates:
        doc.add(WARN, '[loop] enforce = "off": red gates do not stop a push')
    own = prof.project_root / P.PROFILE_DIR / "loop.toml"
    if own.is_file():
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import loop
        try:
            loop.load_graph(prof)
            doc.add(OK, f"loop graph {own}")
        except loop.LoopError as e:
            doc.add(FAIL, f"loop graph {e}")


def run_doctor(profile_arg: Optional[str], root_arg: Optional[str]) -> Doctor:
    doc = Doctor()
    try:
        prof = P.Profile.for_checkout(Path.cwd(), profile_arg)
    except P.ProfileError as e:
        prof = None
        doc.add(FAIL, f"profile invalid: {e}")
    else:
        if prof is None:
            doc.add(FAIL, "no .agent-hq/profile.toml found from the current folder upwards — run /agent-hq:init")
        else:
            doc.add(OK, f"profile {prof.path} ({prof.name}, owner {prof.owner})")
    if prof is None:
        doctor_tools(doc, None)
        return doc

    root = Path(root_arg).resolve() if root_arg else prof.work_root
    if not root.is_dir():
        doc.add(FAIL, f"work root {root} missing — run /agent-hq:init")
    elif not os.access(root, os.W_OK):
        doc.add(FAIL, f"work root {root} is not writable")
    else:
        missing = [f for f in ("Desk.md", "build/board.md", "office/board.md") if not (root / f).is_file()]
        if missing:
            doc.add(FAIL, f"work root {root}: missing {', '.join(missing)} — run /agent-hq:init")
        else:
            doc.add(OK, f"work root {root}")

    if not prof.repos:
        doc.add(WARN, "no [[repos]] in the profile")
    try:
        for repo in prof.repos:
            doctor_repo(doc, prof, repo)
        doctor_gates(doc, prof)
        doctor_work_git(doc, prof, root)
        doctor_tools(doc, prof.project_root)
        doctor_worktree_ignored(doc, prof)
    except HQError as e:  # git missing or unusable
        doc.add(FAIL, str(e))
    return doc


def cmd_doctor(a) -> int:
    doc = run_doctor(a.profile, a.root)
    print(doc.report())
    return 1 if doc.failed else 0


# ---------------------------------------------------------------- CLI

def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="hq.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--profile", help="profile file (default: $AGENT_HQ_PROFILE or .agent-hq/profile.toml upwards)")
    p.add_argument("--root", help="work root override")
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("board", help="move/create a topic line on the board")
    b.add_argument("team"); b.add_argument("id"); b.add_argument("column")
    b.add_argument("--line", help="new line text (with or without '- [ID]')")
    b.add_argument("--slug", help="disambiguate an ID that appears with different slugs")
    b.set_defaults(fn=cmd_board)

    n = sub.add_parser("next-id", help="print the next free topic ID")
    n.add_argument("team")
    n.set_defaults(fn=cmd_next_id)

    lg = sub.add_parser("log", help="append a timestamped, tagged timelog line")
    lg.add_argument("team"); lg.add_argument("id"); lg.add_argument("text", nargs="+")
    lg.add_argument("--stage", help=", ".join(STAGES))
    lg.add_argument("--blockers", type=int)
    lg.add_argument("--minutes", type=float, help="agent minutes spent")
    lg.add_argument("--sid", help="session UUID (prefix)")
    lg.set_defaults(fn=cmd_log)

    s = sub.add_parser("summary", help="append a balance row to the team timelog")
    s.add_argument("team"); s.add_argument("id"); s.add_argument("phase"); s.add_argument("result")
    s.set_defaults(fn=cmd_summary)

    r = sub.add_parser("resume", help="print open board items")
    r.add_argument("team"); r.add_argument("--width", type=int, default=140)
    r.set_defaults(fn=cmd_resume)

    d = sub.add_parser("desk", help="rewrite Desk.md from the boards")
    d.set_defaults(fn=cmd_desk)

    m = sub.add_parser("metrics", help="metrics for a topic (gh read-only)")
    m.add_argument("team"); m.add_argument("id")
    m.add_argument("--pr", help="KEY#N ([[repos]] key), owner/repo#N or PR URL")
    m.add_argument("--write", action="store_true", help="write to topic metrics.md / archive file")
    m.set_defaults(fn=cmd_metrics)

    c = sub.add_parser("commit", help="commit work-root changes (scoped paths only)")
    c.add_argument("message"); c.add_argument("paths", nargs="*")
    c.set_defaults(fn=cmd_commit)

    ic = sub.add_parser("idcheck", help="scan a repo diff + commit messages for leaked process IDs")
    ic.add_argument("repo", help="repo folder or [[repos]] key"); ic.add_argument("base", help="base ref, e.g. origin/main")
    ic.set_defaults(fn=cmd_idcheck)

    pr = sub.add_parser("profile", help="print the resolved profile")
    pr.add_argument("--json", action="store_true")
    pr.set_defaults(fn=cmd_profile)

    dr = sub.add_parser("doctor", help="check the setup (profile, work root, repos, stack skills, tools)")
    dr.set_defaults(fn=None)

    a = p.parse_args(argv)
    if a.cmd == "doctor":
        return cmd_doctor(a)
    try:
        ctx = make_ctx(a.profile, a.root, need_profile=a.cmd == "profile")
        rc = a.fn(ctx, a)
    except (HQError, P.ProfileError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return rc or 0


if __name__ == "__main__":
    sys.exit(main())
