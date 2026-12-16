#!/usr/bin/env python3
"""hq.py — bookkeeping for the agent-hq build and office teams.

Leads, members and the archivist keep the state of the topics (status, timelog, metrics) through this script instead
of reading and editing Markdown files by hand. Python ≥ 3.9 stdlib only; `metrics` additionally calls the
`gh` CLI (read-only), `commit` and `idcheck` call `git`.

Global options
  --profile PATH   profile file (default: env AGENT_HQ_PROFILE, else `.agent-hq/profile.toml` found upwards
                   from cwd)
  --root PATH      work root override (default: [work] root of the profile). With --root and no profile,
                   built-in defaults are used (ID prefixes B/O, no repos).

Topics (source: <team>/topics/<ID>-<slug>/status.md; board.md, resume.md and Desk.md are generated from it)
  new     <team> --slug SLUG --title TEXT [--column C] [--waiting TEXT] [--next TEXT] [--pr KEY#N …]
          New topic with the next free ID: folder plus status.md. Prints the ID and the folder. Safe in parallel.
  set     <ID> [--column C] [--title TEXT] [--waiting TEXT] [--next TEXT] [--pr KEY#N …]
          Changes the named fields. --waiting is the open question to the owner and puts the topic on the Desk;
          --waiting "" clears it. --pr adds a PR. In the build loop `loop.py step` sets the column.
          Columns: Backlog, Research, Decision, Design, Ready, In Progress, Review, Done (case-insensitive
          prefix match).
  list    [<team>] [--all | --waiting | --done [N] | --follow-ups] [--width N]
          Open topics by column with question, next step and PRs. --all adds Backlog, --waiting shows only what
          waits on the owner, --done the last N (20) finished topics, --follow-ups the open boxes in the archive.
  close   <ID> RESULT
          After the archive note is written: puts date, result, elapsed time, agent time and PRs into the
          frontmatter of archive/<ID>-*.md and the topic into column Done.
  views   Rewrites board.md, resume.md and Desk.md (every change does this by itself).
  migrate [--dry-run]
          Once, for a work root from before 0.5: one status.md per open board line. Deletes nothing.
  Until 0.7.0 the older commands still work on the status files: board, next-id, resume, summary, desk.

More commands
  log     <team> <ID> TEXT [--stage S] [--blockers N] [--minutes M] [--sid UUID]
          Appends `- YYYY-MM-DD HH:MM <ID> [stage=<s> blockers=<n> min=<m>] TEXT` to
          <team>/topics/<ID>-*/timelog.md; for an archived topic to the section "## Log" of its archive note.
          Tags are only written when given.
          Stages: gates, reviewer, panel, ui-verifier, bot, owner, post-merge.
  metrics <team> <ID> [--pr KEY#N | owner/repo#N] [--write]
          Metrics block: blockers and rounds per stage (from the log tags only), agent time, PR created →
          merged, prod vs. test lines, change-failure signal (fix/revert PRs touching the same prod files
          within 14 days after merge). KEY resolves via [[repos]] key. Without --pr the last PR of the
          topic is used. --write stores it in topics/<ID>-*/metrics.md or as section "## Metrics" in
          archive/<ID>-*.md.
  commit  <message> [paths...]
          Commits work-root changes if [work] git is true and the work root is inside a git repo. Stages only
          the given paths (relative to the work root, or absolute; must lie inside it) or, without paths, the
          files under the work root that changed since HEAD (incl. untracked). Never stages anything else and
          commits with `--only`, so files other sessions staged stay out.
  harness install|check|remove [opencode] [codex] [--dry-run]
          Skills, roles and hooks for other harnesses, generated into the project (.agents/skills, .opencode, .codex),
          kept out of git, models from profile [harness.<name>]. Run install again after an update of agent-hq.
          Never touches files it did not write; check exits 1 when something is not up to date.
  idcheck <repo-path|repo-key> <base>
          Scans added lines of `git diff <base>...HEAD` and the messages of `git log <base>..HEAD` with the
          profile's leak pattern (topic IDs, WP numbers, ledger / review-round wording). Exit 1 on hits.
  profile [--json]
          Prints the resolved profile, incl. the resolved stack skills per repo (base first, layers
          expanded) and, for a repo path inside a checkout, "subproject <subdir> of <git top-level>".
          --json adds repos[].stack_skills (list, base first), stacks (expanded names), git_root and git_subdir;
          repos[].stack_skill is the top layer only (kept for 0.2 callers).
  doctor
          Checks the setup, one line each (✓ ok, ! warning, ✗ error): profile, work root and topics, per repo (path, git,
          base branch, each stack skill, gates), own loop graph, gh CLI + auth, git user, worktree dir ignored.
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
import time
from pathlib import Path
from typing import Optional

_spec = importlib.util.spec_from_file_location("agent_hq_profile", Path(__file__).resolve().parent / "profile.py")
P = importlib.util.module_from_spec(_spec)
sys.modules.setdefault("agent_hq_profile", P)
_spec.loader.exec_module(P)  # type: ignore[union-attr]

sys.path.insert(0, str(Path(__file__).resolve().parent))
import topics as T  # noqa: E402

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


# ---------------------------------------------------------------- topics

def team_of(ctx: Ctx, tid: str) -> str:
    for team in TEAMS:
        if re.fullmatch(ctx.profile.id_pattern(team), tid):
            return team
    raise HQError(f"'{tid}' is not a topic ID (expected {' or '.join(p + '-NNN' for p in ctx.profile.id_prefixes().values())})")


def status_fields(ctx: Ctx, a) -> dict:
    """Fields of status.md from the options that were given."""
    out = {k: getattr(a, k) for k in ("title", "waiting", "next") if getattr(a, k) is not None}
    if a.column is not None:
        out["column"] = T.resolve_column(a.column)
    for pr in a.pr or []:
        parse_pr(pr, ctx.profile)
    return out


def change(ctx: Ctx, topic, **fields) -> None:
    """Write fields, refresh the views, warn when another session is at the same topic."""
    T.require_migrated(ctx.root)
    warning = T.claim(ctx.profile, topic.id)
    T.save(topic, **fields)
    T.write_views(ctx.root, ctx.profile)
    if warning:
        print(f"! {warning}", file=sys.stderr)


def cmd_new(ctx: Ctx, a) -> None:
    team_dir(ctx, a.team)
    T.require_migrated(ctx.root)
    fields = status_fields(ctx, a)
    topic = T.create(ctx.root, a.team, ctx.profile.id_prefix(a.team), a.slug, **fields, prs=a.pr or [])
    T.claim(ctx.profile, topic.id)
    T.write_views(ctx.root, ctx.profile)
    print(f"{topic.id} -> {topic.folder}")


def cmd_set(ctx: Ctx, a) -> None:
    team_of(ctx, a.id)
    topic = T.find(ctx.root, a.id)
    fields = status_fields(ctx, a)
    if a.pr:
        fields["prs"] = list(dict.fromkeys([*topic.prs, *a.pr]))
    if not fields:
        raise HQError("nothing to set (--column, --title, --waiting, --next, --pr)")
    change(ctx, topic, **fields)
    print(f"{a.id}: " + ", ".join(f"{k} = {', '.join(v) if isinstance(v, list) else v or '(empty)'}" for k, v in fields.items()))


def cut(text: str, width: int) -> str:
    return text if len(text) <= width else text[: width - 1] + "…"


def open_lines(ctx: Ctx, topics: list, width: int, columns: list) -> list[str]:
    out = []
    for col in columns:
        rows = [t for t in topics if not t.error and t.column == col]
        if rows:
            out.append(f"{col}:")
        for t in rows:
            out.append("  " + cut(T.headline(t) + (f" · {', '.join(t.prs)}" if t.prs else ""), width))
            out += [f"    {label}: {cut(t.text(key), width)}" for key, label in (("waiting", "waiting"), ("next", "next")) if t.text(key)]
    return out


def cmd_list(ctx: Ctx, a) -> None:
    teams = [a.team] if a.team else list(TEAMS)
    for team in teams:
        team_dir(ctx, team)
    if T.unmigrated(ctx.root):
        T.require_migrated(ctx.root)
    topics = T.load(ctx.root, a.team)
    for t in topics:
        if t.error:
            print(f"! {t.folder.name}: {t.error}", file=sys.stderr)
    if a.follow_ups:
        rows = [cut(f"[{tid}] {text}", a.width) for team in teams for tid, text, _ in T.follow_ups(ctx.root, team)]
        print("\n".join(rows) if rows else "(no open follow-ups)")
        return
    if a.done is not None:
        rows = [d for team in teams for d in T.finished(ctx.root, team, topics)]
        rows.sort(key=lambda d: (d.closed, T.number(d.id)), reverse=True)
        for d in rows[: a.done]:
            print(cut(f"{d.closed or '—':<10} [{d.id}] {d.slug}" + (f" — {d.result}" if d.result else "")
                      + (f" ({d.facts})" if d.facts else ""), a.width))
        if len(rows) > a.done:
            print(f"{len(rows) - a.done} more: --done {len(rows)}")
        elif not rows:
            print("(nothing finished yet)")
        return
    if a.waiting:
        topics = [t for t in topics if t.is_open and (t.text("waiting") or t.column in ("Decision", "Review"))]
    lines = open_lines(ctx, topics, a.width, T.COLUMNS[:-1] if a.all else T.COLUMNS[1:-1])
    print("\n".join(lines) if lines else "(no open topics)")
    if not a.waiting:
        backlog = sum(not t.error and t.column == "Backlog" for t in topics)
        ends = sum(len(T.follow_ups(ctx.root, team)) for team in teams)
        more = [f"{backlog} in the backlog (--all)"] * bool(backlog and not a.all) + [f"{ends} open follow-ups (--follow-ups)"] * bool(ends)
        if more:
            print("Also: " + " · ".join(more))


def cmd_close(ctx: Ctx, a) -> None:
    team = team_of(ctx, a.id)
    T.require_migrated(ctx.root)
    have = any((ctx.root / team / "topics").glob(f"{a.id}-*"))
    topic = T.find(ctx.root, a.id) if have else None
    note = ctx.root / team / "archive" / f"{topic.folder.name}.md" if topic else T.archive_note(ctx.root, a.id)
    if note is None or not note.is_file():
        raise HQError(f"no archive note {team}/archive/{topic.folder.name if topic else a.id + '-*'}.md: write it first, "
                      "close adds the balance to it")
    meta, _ = T.read_meta(note)
    entries, _ = topic_entries(team_dir(ctx, team), a.id)
    fields = {"id": a.id, "title": topic.text("title") if topic else meta.get("title", ""),
              "closed": now().strftime("%Y-%m-%d"), "result": a.result, **balance(entries, now())}
    if topic and topic.prs:
        fields["prs"] = topic.prs
    T.write_text(note, T.merge_meta(note.read_text(encoding="utf-8"), {k: v for k, v in fields.items() if v}))
    if topic:
        T.save(topic, column="Done", waiting="", next="")
    T.write_views(ctx.root, ctx.profile)
    print(f"{a.id} closed: {a.result}" + "".join(f" · {k} {fields[k]}" for k in ("elapsed", "agent") if k in fields))


def cmd_views(ctx: Ctx, a) -> None:
    if not ctx.root.is_dir():
        raise HQError(f"work root missing: {ctx.root}")
    print("\n".join(f"-> {p}" for p in T.write_views(ctx.root, ctx.profile)))


def cmd_migrate(ctx: Ctx, a) -> None:
    if not ctx.root.is_dir():
        raise HQError(f"work root missing: {ctx.root}")
    import migrate
    print("\n".join(migrate.run(ctx.root, ctx.profile, a.dry_run)))


# ---------------------------------------------------------------- commands from before 0.5 (until 0.7.0)

def older(instead: str) -> None:
    print(f"! older command, removed in 0.7.0. Now: {instead}", file=sys.stderr)


def cmd_board(ctx: Ctx, a) -> None:
    older("hq.py set <ID> --column … (a new topic: hq.py new)")
    check_id(ctx, a.team, a.id)
    T.require_migrated(ctx.root)
    import migrate
    column = T.resolve_column(a.column)
    slug, title, prs = migrate.fields_of(ctx.profile, re.sub(r"^(- )?(\[[^\]]*\]\s*)?", "", a.line)) if a.line else ("", "", [])
    if a.slug and slug != a.slug:
        slug, title = a.slug, " ".join(x for x in (slug, title) if x) if slug else title
    try:
        topic = T.find(ctx.root, a.id)
    except T.TopicError:
        if not (slug or title) or T.archive_note(ctx.root, a.id):
            raise
        folder = team_dir(ctx, a.team) / "topics" / f"{a.id}-{slug or migrate.slugify(title)}"
        folder.mkdir(parents=True)
        topic = T.Topic(a.team, folder)
    fields = {"column": column, **({"title": title} if title else {}), **({"prs": list(dict.fromkeys([*topic.prs, *prs]))} if prs else {})}
    change(ctx, topic, **fields)
    print(f"{a.id} -> {column}")


def cmd_next_id(ctx: Ctx, a) -> None:
    older("hq.py new <team> --slug … --title … (reserves the ID)")
    team_dir(ctx, a.team)
    prefix = ctx.profile.id_prefix(a.team)
    print(f"{prefix}-{max(T.used_numbers(ctx.root, a.team, prefix), default=0) + 1:03d}")


def cmd_resume(ctx: Ctx, a) -> None:
    older(f"hq.py list {a.team}")
    a.all = a.waiting = a.follow_ups = False
    a.done = None
    cmd_list(ctx, a)


def cmd_summary(ctx: Ctx, a) -> None:
    older("hq.py close <ID> RESULT")
    check_id(ctx, a.team, a.id)
    a.result = f"{a.phase}: {a.result}"
    cmd_close(ctx, a)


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
        target = archive_file(tdir, a.id)
        if target is None:
            raise HQError(f"neither topics/{a.id}-* nor archive/{a.id}-*.md exists")
        if "\n## Log\n" not in target.read_text(encoding="utf-8"):
            append_line(target, "\n## Log")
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
    """Timelog entries of a topic: its own timelog, else the archive note, else the team timelog from before 0.5."""
    td = topic_dir(tdir, tid)
    src = td / "timelog.md" if td else archive_file(tdir, tid)
    if not td and (src is None or not any(map(parse_entry, src.read_text(encoding="utf-8").splitlines()))):
        src = tdir / "timelog.md"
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


def balance(entries: list[Entry], end: dt.datetime) -> dict[str, str]:
    """Elapsed time since the first log line and the sum of the agent minutes, for the archive note."""
    out = {}
    if entries:
        start = min(e.when for e in entries)
        out = {"started": start.strftime("%Y-%m-%d %H:%M"), "elapsed": fmt_minutes((end - start).total_seconds() / 60)}
    mins = agent_minutes(entries)
    return {**out, "agent": fmt_minutes(mins)} if mins is not None else out


# ---------------------------------------------------------------- metrics: tags

def stage_stats(entries: list[Entry]) -> dict[str, dict[str, int]]:
    """Per stage: blockers = sum of `blockers=`, rounds = number of entries tagged with that stage."""
    stats = {s: {"blockers": 0, "rounds": 0} for s in STAGES}
    for e in entries:
        if e.stage in stats:
            stats[e.stage]["rounds"] += 1
            stats[e.stage]["blockers"] += e.blockers
    return stats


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


def last_pr(ctx: Ctx, team: str, tid: str) -> Optional[str]:
    """The newest PR in the topic's status.md or archive note."""
    td, arch = topic_dir(team_dir(ctx, team), tid), archive_file(team_dir(ctx, team), tid)
    for path in (td / T.STATUS if td else None, arch):
        if path and path.is_file():
            prs = T.as_list(T.read_meta(path)[0].get("prs"))
            if prs:
                return prs[-1]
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
    if entries:
        out.append(f"- First/last entry: {entries[0].when:%Y-%m-%d %H:%M} -> {entries[-1].when:%Y-%m-%d %H:%M}")
    pr_spec = pr_spec or last_pr(ctx, team, tid)
    if pr_spec:
        try:
            out += pr_metrics(pr_spec, ctx.profile)
        except HQError as e:
            out.append(f"- PR metrics unavailable: {e}")
    else:
        out.append("- PR: none given and none in the topic (`--pr KEY#N`)")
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


def git_write(cwd: Path, *args: str) -> None:
    """A git command that needs the index: tried again for a few seconds while another session holds the lock."""
    for wait in (0.2, 0.5, 1, 2, 4, 0):
        res = git(cwd, *args, check=False)
        if res.returncode == 0:
            return
        if "index.lock" not in res.stderr and "cannot lock ref" not in res.stderr or not wait:
            raise HQError(f"git {' '.join(args[:2])}: {res.stderr.strip()[:300]}")
        time.sleep(wait)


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
    views = tracked_views(top, root)
    if views:  # a commit takes a file out of git only when it is gone from disk; they are written again below
        for v in views:
            (top / v).unlink(missing_ok=True)
    try:
        return commit_paths(ctx, top, message, paths, views)
    finally:
        if views:
            T.write_views(root, ctx.profile)


def tracked_views(top: Path, root: Path) -> list[str]:
    """Generated views that git still tracks from before 0.5 (repo-relative)."""
    files = [root / v for v in T.VIEWS]
    if T.unmigrated(root) or not all(T.is_view(f) for f in files if f.is_file()):
        return []
    res = git(top, "ls-files", "-z", "--", *map(str, files))
    return [p for p in res.stdout.split("\0") if p]


def commit_paths(ctx: Ctx, top: Path, message: str, paths: list[str], views: list[str]) -> str:
    root = ctx.root
    if paths:
        rels = list(views)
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
    git_write(top, "add", "--all", "--", *targets)
    git_write(top, "commit", "--quiet", "-m", message, "--only", "--", *targets)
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
    """Doctor lines for a repo's stacks: names that are gone, else one line per resolved skill (base first)."""
    res = P.resolve_stack_skills(repo)
    gone = [(n, P.RETIRED_STACKS[n]) for n in P.stack_names(repo) if n in P.RETIRED_STACKS]
    if gone and res["kind"] != "explicit":
        return [(FAIL, f"stack '{n}' no longer exists — set stack = \"{new}\" (loads {', '.join(P.expand_stacks([new]))})")
                for n, new in gone]
    if res["kind"] == "none":
        return [(WARN, "no stack skill — gates must be in .agent-hq/learnings.md")]
    return [check_stack_skill(prof, repo, e) for e in res["entries"]]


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


def doctor_topics(doc: Doctor, prof, root: Path) -> None:
    """The team folders, the status files and the views made from them."""
    missing = [t for t in TEAMS if not (root / t).is_dir()]
    if missing:
        doc.add(FAIL, f"work root {root}: missing {', '.join(m + '/' for m in missing)} — run /agent-hq:init")
        return
    old = T.unmigrated(root)
    if old:
        doc.add(FAIL, f"work root {root}: {', '.join(os.path.relpath(p, root) for p in old)} from before 0.5 — "
                      "hq.py migrate --dry-run, then hq.py migrate")
        return
    doc.add(OK, f"work root {root}")
    topics = T.load(root)
    for t in topics:
        if t.error:
            doc.add(WARN, f"topic {t.folder.name}: {t.error} — hq.py set {t.id} --column <column>, or correct the file")
    seen: dict[str, list[str]] = {}
    for team in TEAMS:
        for sub in ("topics", "archive"):
            for p in sorted((root / team / sub).glob("*.md" if sub == "archive" else "*")):
                m = T.NAME_RE.match(p.stem if sub == "archive" else p.name)
                if m and (sub == "archive" or p.is_dir()):
                    seen.setdefault(m.group(1), []).append(m.group(2))
    running = {t.id for t in topics}
    for tid, slugs in seen.items():
        if tid in running and len(set(slugs)) > 1:
            doc.add(WARN, f"ID {tid} is used for different topics ({', '.join(sorted(set(slugs)))}) — rename one folder to a free ID")
    if not all((root / v).is_file() for v in T.VIEWS):
        doc.add(WARN, "board.md, resume.md or Desk.md missing — hq.py views writes them")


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
        doctor_topics(doc, prof, root)

    if not prof.repos:
        doc.add(WARN, "no [[repos]] in the profile")
    try:
        for repo in prof.repos:
            doctor_repo(doc, prof, repo)
        doctor_gates(doc, prof)
        doctor_harness(doc, prof)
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


# ---------------------------------------------------------------- other harnesses

def cmd_harness(ctx: Ctx, a) -> int:
    import harness as H
    try:
        return run_harness(H, ctx.profile, a)
    except H.HarnessError as e:
        raise HQError(str(e)) from e


def run_harness(H, prof, a) -> int:
    if prof is None or prof.path is None:
        raise HQError("no profile found — create .agent-hq/profile.toml first")
    now = H.manifest(prof)["harnesses"]
    wrong = [n for n in a.names if n not in P.HARNESSES]
    if wrong or (a.action == "install" and not (a.names or now)):
        raise HQError(f"name a harness: {', '.join(P.HARNESSES)} (Claude Code loads the plugins itself)")
    if a.action == "install":
        want = [n for n in P.HARNESSES if n in now or n in a.names]
    elif a.action == "remove":
        want = [n for n in now if a.names and n not in a.names]
    else:
        want = now
    if a.action == "check" and not now:
        print("no other harness installed")
        return 0
    is_dry = a.action == "check" or a.dry_run
    todo = H.plan(prof, want) if is_dry else H.apply(prof, want)
    for word, rels in (("would write" if is_dry else "wrote", todo["write"]),
                       ("would remove" if is_dry else "removed", todo["remove"])):
        if rels:
            print(f"{word} {len(rels)} files" + "".join(f"\n  {r}" for r in rels))
    for rel in todo["keep"]:
        print(f"! {rel} is not from agent-hq or was edited by hand: left as it is")
    if not any(todo.values()):
        print(f"up to date: {', '.join(want) or 'no other harness'}")
    if a.action == "install" and not is_dry:
        print("Restart the harness in this project." + (" Codex: trust the hooks once with /hooks." if "codex" in want else ""))
        print("Recommended: the push gate in git itself, per repository: gates.py hook --wt <checkout>")
    return 1 if todo["keep"] or (a.action == "check" and any(todo.values())) else 0


def doctor_harness(doc: Doctor, prof) -> None:
    import harness as H
    now = H.manifest(prof)["harnesses"]
    if not now:
        return
    try:
        changed = sum(len(v) for v in H.plan(prof, now).values())
    except H.HarnessError as e:
        doc.add(WARN, f"harness files for {', '.join(now)}: {e}")
        return
    if changed:
        doc.add(WARN, f"harness files for {', '.join(now)}: {changed} not up to date — hq.py harness install")
    else:
        doc.add(OK, f"harness files for {', '.join(now)} up to date")
    import gates
    for repo in prof.repos:
        where = prof.resolve_path(repo["path"])
        if not where.is_dir() or not any(g["repo"] in ("", repo["key"]) for g in prof.data["gates"]):
            continue
        if gates.hook_state(where)[0] == "missing":
            doc.add(WARN, f"{repo['key']}: no git pre-push hook, so only the harness holds the push gate — gates.py hook --wt {where}")


# ---------------------------------------------------------------- CLI

def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="hq.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--profile", help="profile file (default: $AGENT_HQ_PROFILE or .agent-hq/profile.toml upwards)")
    p.add_argument("--root", help="work root override")
    sub = p.add_subparsers(dest="cmd", required=True)

    nw = sub.add_parser("new", help="new topic: reserves the ID, creates folder and status.md")
    nw.add_argument("team"); nw.add_argument("--slug", required=True)
    st = sub.add_parser("set", help="change fields of a topic's status.md")
    st.add_argument("id")
    for x in (nw, st):
        x.add_argument("--title", required=x is nw, help="one line: what the topic is about")
        x.add_argument("--column", help=", ".join(T.COLUMNS))
        x.add_argument("--waiting", help="open question to the owner; \"\" clears it")
        x.add_argument("--next", help="next step")
        x.add_argument("--pr", action="append", help="KEY#N, owner/repo#N or PR URL; repeatable")
    nw.set_defaults(fn=cmd_new)
    st.set_defaults(fn=cmd_set)

    ls = sub.add_parser("list", help="open topics; or what waits, what is done, what was left over")
    ls.add_argument("team", nargs="?")
    which = ls.add_mutually_exclusive_group()
    which.add_argument("--all", action="store_true", help="with the backlog")
    which.add_argument("--waiting", action="store_true", help="only what waits on the owner")
    which.add_argument("--done", nargs="?", type=int, const=20, help="the last N (20) finished topics")
    which.add_argument("--follow-ups", action="store_true", help="unchecked boxes under ## Follow-ups in the archive")
    ls.add_argument("--width", type=int, default=200)
    ls.set_defaults(fn=cmd_list)

    cl = sub.add_parser("close", help="balance into the archive note, topic to Done")
    cl.add_argument("id"); cl.add_argument("result")
    cl.set_defaults(fn=cmd_close)

    v = sub.add_parser("views", aliases=["desk"], help="rewrite board.md, resume.md and Desk.md")
    v.set_defaults(fn=cmd_views)

    mi = sub.add_parser("migrate", help="once: a work root from before 0.5 gets one status.md per topic")
    mi.add_argument("--dry-run", action="store_true")
    mi.set_defaults(fn=cmd_migrate)

    b = sub.add_parser("board", help="older form of set / new (until 0.7.0)")
    b.add_argument("team"); b.add_argument("id"); b.add_argument("column")
    b.add_argument("--line"); b.add_argument("--slug")
    b.set_defaults(fn=cmd_board)

    n = sub.add_parser("next-id", help="older form of new (until 0.7.0)")
    n.add_argument("team")
    n.set_defaults(fn=cmd_next_id)

    lg = sub.add_parser("log", help="append a timestamped, tagged timelog line")
    lg.add_argument("team"); lg.add_argument("id"); lg.add_argument("text", nargs="+")
    lg.add_argument("--stage", help=", ".join(STAGES))
    lg.add_argument("--blockers", type=int)
    lg.add_argument("--minutes", type=float, help="agent minutes spent")
    lg.add_argument("--sid", help="session UUID (prefix)")
    lg.set_defaults(fn=cmd_log)

    s = sub.add_parser("summary", help="older form of close (until 0.7.0)")
    s.add_argument("team"); s.add_argument("id"); s.add_argument("phase"); s.add_argument("result")
    s.set_defaults(fn=cmd_summary)

    r = sub.add_parser("resume", help="older form of list (until 0.7.0)")
    r.add_argument("team"); r.add_argument("--width", type=int, default=200)
    r.set_defaults(fn=cmd_resume)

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

    ha = sub.add_parser("harness", help="skills, roles and hooks for OpenCode and Codex")
    ha.add_argument("action", choices=("install", "check", "remove")); ha.add_argument("names", nargs="*", metavar="NAME")
    ha.add_argument("--dry-run", action="store_true")
    ha.set_defaults(fn=cmd_harness)

    dr = sub.add_parser("doctor", help="check the setup (profile, work root, repos, stack skills, tools)")
    dr.set_defaults(fn=None)

    a = p.parse_args(argv)
    if a.cmd == "doctor":
        return cmd_doctor(a)
    try:
        ctx = make_ctx(a.profile, a.root, need_profile=a.cmd == "profile")
        rc = a.fn(ctx, a)
    except (HQError, T.TopicError, P.ProfileError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return rc or 0


if __name__ == "__main__":
    sys.exit(main())
