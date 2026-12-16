"""topics.py — where the topics stand. Used by hq.py and loop.py. Python >= 3.9, standard library only.

The source is one file per topic, `<team>/topics/<ID>-<slug>/status.md`; a finished topic keeps its result in the
frontmatter of `<team>/archive/<ID>-<slug>.md`. `board.md`, `resume.md` and `Desk.md` are views of these files: every
change rewrites them, nobody edits them, git ignores them.

Parallel sessions need no lock: each topic has its own file, every file is replaced in one go, an ID is reserved by a
file only one process can create, and `write_views` starts over when a topic changed while it was writing.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
from pathlib import Path
from typing import Any, Iterable, Optional

COLUMNS = ["Backlog", "Research", "Decision", "Design", "Ready", "In Progress", "Review", "Done"]
CLOSED_COLUMNS = ("Backlog", "Done")
TEAMS = ("build", "office")
FIELDS = ("id", "title", "column", "flow", "step", "waiting", "next", "prs", "updated")
STATUS = "status.md"
VIEWS = ("Desk.md", *(f"{t}/{v}" for t in TEAMS for v in ("board.md", "resume.md")))
GENERATED = "generated: hq.py"
DONE_SHOWN = 10
RECENT_MIN = 30
DESK_DOCS = ("decision-round.md", "design.md", "draft.md", "research.md", "brief.md")
NAME_RE = re.compile(r"^([A-Z][A-Z0-9]*-\d{3,})-(.+)$")
SLUG_RE = re.compile(r"[a-z0-9][a-z0-9._-]*")
FOLLOW_UP_RE = re.compile(r"^\s*[-*] \[ \] (.+)$")


class TopicError(Exception):
    pass


def stamp() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M")


# ---------------------------------------------------------------- frontmatter

KEY_RE = re.compile(r"^([A-Za-z_][\w-]*):(?:[ \t]+(.*?))?[ \t]*$")
PLAIN_RE = re.compile(r"[^\W\d_][^:#\n\"'\[\]{}]*")  # everything else is written as a quoted string
RESERVED = {"true", "false", "null", "yes", "no", "on", "off"}


def _scalar(raw: str) -> str:
    raw = raw.strip()
    if len(raw) > 1 and raw[0] == raw[-1] == '"':
        try:
            return str(json.loads(raw))
        except ValueError:
            return raw[1:-1]
    if len(raw) > 1 and raw[0] == raw[-1] == "'":
        return raw[1:-1].replace("''", "'")
    return "" if raw in ("null", "~") else raw


def _value(raw: str, more: list[str]) -> Any:
    """Value of a key from the rest of its line and the indented or `- ` lines below it."""
    more = [line for line in more if not line.startswith("#")]
    if raw[:1] in "|>" and raw:
        return " ".join(line.strip() for line in more if line.strip())
    if raw.startswith("["):
        inner = " ".join([raw, *(m.strip() for m in more)]).strip()
        inner = inner[1:-1] if inner.endswith("]") else inner[1:]
        return [_scalar(p) for p in re.findall(r'"(?:[^"\\]|\\.)*"|\'(?:[^\']|\'\')*\'|[^,\s][^,]*', inner)]
    items = [m.strip() for m in more if m.strip()]
    if not raw and items and all(i.startswith("-") for i in items):
        return [_scalar(i[1:]) for i in items]
    return _scalar(" ".join([raw, *items]))


def split(text: str) -> tuple[list[tuple[str, list[str]]], str]:
    """([(key, its raw lines)], body). Lines that belong to no key are kept under the key ''."""
    lines = text.lstrip("﻿").splitlines()
    if not lines or lines[0].strip() != "---":
        return [], text
    end = next((i for i, line in enumerate(lines[1:], 1) if line.strip() == "---"), None)
    if end is None:
        raise TopicError("the frontmatter has no closing ---")
    blocks: list[tuple[str, list[str]]] = []
    for line in lines[1:end]:
        m = KEY_RE.match(line)
        if m:
            blocks.append((m.group(1), [line]))
        elif blocks:
            blocks[-1][1].append(line)
        else:
            blocks.append(("", [line]))
    return blocks, "\n".join(lines[end + 1:])


def read_meta(path: Path) -> tuple[dict[str, Any], str]:
    """(frontmatter, body) of a note."""
    try:
        blocks, body = split(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, TopicError) as e:
        raise TopicError(f"{path}: {e}") from e
    meta = {}
    for key, raw in blocks:
        if key:
            meta[key] = _value((KEY_RE.match(raw[0]).group(2) or ""), raw[1:])  # type: ignore[union-attr]
    return meta, body


def _line(key: str, value: Any) -> str:
    def q(v: str) -> str:
        v = " ".join(str(v).split())
        plain = PLAIN_RE.fullmatch(v) and v.lower() not in RESERVED and not v.endswith(" ")
        return v if plain or re.fullmatch(r"\d{4}-\d{2}-\d{2}( \d{2}:\d{2})?", v) else json.dumps(v, ensure_ascii=False)
    if isinstance(value, (list, tuple)):
        return f"{key}: [{', '.join(json.dumps(str(v), ensure_ascii=False) for v in value)}]"
    return f"{key}: {q(value)}" if str(value).strip() else f"{key}:"


def merge_meta(text: str, changes: dict[str, Any]) -> str:
    """`text` with the given frontmatter keys set. Other keys, their formatting and the body stay; None drops a key."""
    blocks, body = split(text)
    left = dict(changes)
    out: list[str] = []
    for key, raw in blocks:
        if key not in changes:
            out += raw
        elif key in left and left[key] is not None:
            out.append(_line(key, left.pop(key)))
    out += [_line(k, v) for k, v in left.items() if v is not None]
    return "\n".join(["---", *out, "---", body.rstrip("\n")]).rstrip("\n") + "\n"


def write_text(path: Path, text: str) -> None:
    """Replace the file in one go: a reader sees the old or the new text, never half of it."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


# ---------------------------------------------------------------- topics

class Topic:
    """One topic folder. `error` is set when its status.md is missing or unreadable."""

    def __init__(self, team: str, folder: Path):
        m = NAME_RE.match(folder.name)
        self.team, self.folder = team, folder
        self.id, self.slug = (m.group(1), m.group(2)) if m else (folder.name, "")
        self.meta: dict[str, Any] = {}
        self.body, self.error = "", ""
        if not self.path.is_file():
            self.error = "has no status.md"
            return
        try:
            self.meta, self.body = read_meta(self.path)
        except TopicError as e:
            self.error = str(e)
            return
        try:
            self.meta["column"] = resolve_column(self.text("column"))
        except TopicError as e:
            self.error = str(e)

    @property
    def path(self) -> Path:
        return self.folder / STATUS

    def text(self, key: str) -> str:
        v = self.meta.get(key, "")
        return ", ".join(map(str, v)) if isinstance(v, list) else str(v)

    @property
    def column(self) -> str:
        return self.text("column")

    @property
    def prs(self) -> list[str]:
        return as_list(self.meta.get("prs"))

    @property
    def is_open(self) -> bool:
        return not self.error and self.column not in CLOSED_COLUMNS


def as_list(v: Any) -> list[str]:
    return [str(p) for p in v if str(p).strip()] if isinstance(v, list) else [str(v)] if v else []


def resolve_column(name: str) -> str:
    key = re.sub(r"[\s_-]+", " ", name.strip().lower())
    for col in COLUMNS:
        if col.lower() == key:
            return col
    hits = [c for c in COLUMNS if c.lower().startswith(key)] if key else []
    if len(hits) == 1:
        return hits[0]
    raise TopicError(f"unknown column '{name}' (one of: {', '.join(COLUMNS)})")


def number(tid: str) -> tuple[str, int]:
    prefix, _, nr = tid.rpartition("-")
    return prefix, int(nr) if nr.isdigit() else 0


def load(root: Path, team: Optional[str] = None) -> list[Topic]:
    """All topic folders, newest change first."""
    out = [Topic(t, d) for t in ([team] if team else TEAMS) for d in sorted((root / t / "topics").glob("*"))
           if NAME_RE.match(d.name) and d.is_dir()]
    return sorted(out, key=lambda t: (t.text("updated"), number(t.id)), reverse=True)


def find(root: Path, tid: str) -> Topic:
    hits = [d for t in TEAMS for d in sorted((root / t / "topics").glob(f"{tid}-*")) if d.is_dir()]
    if not hits:
        done = archive_note(root, tid)
        raise TopicError(f"{tid} is archived: {done}" if done else
                         f"no topic folder for {tid} in {root} (a new topic: hq.py new <team> --slug … --title …)")
    if len(hits) > 1:
        raise TopicError(f"{tid} has several folders: {', '.join(h.name for h in hits)}. Rename all but one to a free ID")
    return Topic(hits[0].parent.parent.name, hits[0])


def archive_note(root: Path, tid: str) -> Optional[Path]:
    hits = [p for t in TEAMS for p in sorted((root / t / "archive").glob(f"{tid}-*.md"))]
    return hits[0] if hits else None


def save(topic: Topic, **changes: Any) -> Topic:
    """Write the changed fields of a topic's status.md. Does not touch the views."""
    text = topic.path.read_text(encoding="utf-8") if topic.path.is_file() else ""
    base = {} if text else {"id": topic.id, "title": topic.slug, "column": "Backlog", "flow": "", "step": "",
                               "waiting": "", "next": "", "prs": []}
    merged = {**base, "updated": stamp(), **changes}
    ordered = {k: merged[k] for k in FIELDS if k in merged}
    write_text(topic.path, merge_meta(text, ordered))
    return Topic(topic.team, topic.folder)


def session_id() -> str:
    """The session of the harness that runs this command, or "" outside one. AGENT_HQ_SESSION_ID is set by our
    OpenCode plugin; Codex may run below Claude Code and then inherits its variable, so Codex comes first."""
    return next((os.environ[k] for k in ("AGENT_HQ_SESSION_ID", "CODEX_SESSION_ID", "CLAUDE_CODE_SESSION_ID")
                 if os.environ.get(k)), "")


def claim(prof: Any, tid: str) -> str:
    """Note this session as the last one that changed the topic. Returns a warning when another one did so recently."""
    sid = session_id()
    if not sid or prof.path is None:
        return ""
    path = prof.state_path("sessions", f"{tid}.json")
    try:
        last = json.loads(path.read_text(encoding="utf-8"))
        age = (dt.datetime.now() - dt.datetime.fromtimestamp(path.stat().st_mtime)).total_seconds() / 60
        other = last["sid"] != sid and age < RECENT_MIN
    except (OSError, ValueError, KeyError, TypeError):
        age, other = 0.0, False
    write_text(path, json.dumps({"sid": sid}))
    return f"{tid} was changed by another session {age:.0f} min ago. Is it still working on this topic?" if other else ""


# ---------------------------------------------------------------- IDs

def used_numbers(root: Path, team: str, prefix: str) -> set[int]:
    pat = re.compile(r"\b" + re.escape(prefix) + r"-(\d{3,})\b")
    tdir = root / team
    nums = {int(m.group(1)) for sub in ("topics", "archive", "inbox") if (tdir / sub).is_dir()
            for p in (tdir / sub).iterdir() for m in [pat.match(p.name)] if m}
    for name in ("board.md", "board-old.md", "timelog.md"):  # projects from before 0.5
        if (tdir / name).is_file() and not is_view(tdir / name):
            nums |= {int(m.group(1)) for m in pat.finditer((tdir / name).read_text(encoding="utf-8"))}
    return nums


def create(root: Path, team: str, prefix: str, slug: str, **fields: Any) -> Topic:
    """New topic folder with the next free ID. Safe with parallel calls: the reservation file exists only once, and
    the number is checked again while it is held."""
    if not SLUG_RE.fullmatch(slug):
        raise TopicError(f"slug {slug!r}: lower case letters, digits, '-', '_' and '.' only")
    hold = root / team / "topics"
    hold.mkdir(parents=True, exist_ok=True)
    nr = max(used_numbers(root, team, prefix), default=0) + 1
    while True:
        ticket = hold / f".{prefix}-{nr:03d}.reserved"
        try:
            os.close(os.open(ticket, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        except FileExistsError:
            nr += 1
            continue
        try:
            if nr in used_numbers(root, team, prefix):
                nr += 1
                continue
            folder = hold / f"{prefix}-{nr:03d}-{slug}"
            folder.mkdir()
            return save(Topic(team, folder), **fields)
        finally:
            ticket.unlink()


# ---------------------------------------------------------------- finished topics

class Done:
    """A finished topic: an archive note, or a topic in column Done that is not archived yet."""

    def __init__(self, team: str, tid: str, slug: str, closed: str = "", result: str = "", facts: str = "",
                 prs: Iterable[str] = (), path: Optional[Path] = None):
        self.team, self.id, self.slug, self.closed, self.result = team, tid, slug, closed, result
        self.facts, self.prs, self.path = facts, list(prs), path


def legacy_balance(root: Path, team: str) -> dict[str, tuple[str, str]]:
    """{ID: (date, result)} from the team timelog.md that versions before 0.5 kept; the last row of an ID wins."""
    path, out = root / team / "timelog.md", {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            cells = [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
            if line.startswith("|") and len(cells) == 4 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", cells[0]):
                out[cells[1]] = (cells[0], f"{cells[2]}: {cells[3]}")
    return out


def finished(root: Path, team: str, topics: list[Topic]) -> list[Done]:
    """Finished topics of a team, newest first."""
    old = legacy_balance(root, team)
    folders = {(t.id, t.slug): t for t in topics if t.team == team}  # by slug too: an old ID may exist twice
    out = []
    for p in (root / team / "archive").glob("*.md"):
        m = NAME_RE.match(p.stem)
        if not m:
            continue
        try:
            meta, body = read_meta(p)
        except TopicError:
            meta, body = {}, ""
        tid = m.group(1)
        topic = folders.get((tid, m.group(2)))
        if topic and not (meta.get("closed") and topic.column == "Done"):
            continue  # not closed yet, or taken up again
        date, result = old.get(tid, ("", ""))
        head = re.search(r"(?m)^# (.+)$", body)
        facts = ", ".join(f"{k} {meta[k]}" for k in ("elapsed", "agent") if meta.get(k))
        out.append(Done(team, tid, m.group(2), str(meta.get("closed") or date),
                        str(meta.get("result") or result or (head.group(1) if head else "")), facts,
                        as_list(meta.get("prs")), p))
    closed = {(d.id, d.slug) for d in out}
    out += [Done(team, t.id, t.slug, t.text("updated")[:10], t.text("title"), prs=t.prs, path=t.path)
            for t in folders.values() if not t.error and t.column == "Done" and (t.id, t.slug) not in closed]
    return sorted(out, key=lambda d: (d.closed, number(d.id)), reverse=True)


def follow_ups(root: Path, team: str) -> list[tuple[str, str, Path]]:
    """(ID, text, note) of every unchecked box under `## Follow-ups` in the archive."""
    out = []
    for p in sorted((root / team / "archive").glob("*.md"), key=lambda p: number(p.stem.split("-")[0])):
        m = NAME_RE.match(p.stem)
        if not m:
            continue
        inside = False
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("## "):
                inside = bool(re.match(r"(open )?follow-?ups?\b", line[3:].strip().lower()))
            elif inside and FOLLOW_UP_RE.match(line):
                out.append((m.group(1), FOLLOW_UP_RE.match(line).group(1).strip(), p))  # type: ignore[union-attr]
    return sorted(out, key=lambda f: number(f[0]))


# ---------------------------------------------------------------- views

def pr_link(prof: Any, spec: str) -> str:
    """`web#512` as a Markdown link when the profile knows the repo."""
    m = re.fullmatch(r"(?:https://github\.com/)?([\w.-]+(?:/[\w.-]+)?)(?:#|/pull/)(\d+)", spec.strip())
    if not m:
        return spec
    name, nr = m.group(1), m.group(2)
    repo = name if "/" in name else (prof.repo(name) or {}).get("github", "")
    return f"[{name}#{nr}](https://github.com/{repo}/pull/{nr})" if repo else f"{name}#{nr}"


def _rel(root: Path, base: Path, path: Path) -> str:
    return os.path.relpath(path, base).replace(os.sep, "/").replace(" ", "%20")


def headline(t: Topic) -> str:
    title = t.text("title")
    return f"[{t.id}] {t.slug}" + (f" — {title}" if title and title != t.slug else "")


def _head(title: str, about: str) -> list[str]:
    return ["---", GENERATED, "---", "", f"# {title}", "",
            f"{about} Generated from the topics' `{STATUS}`, rewritten on every change: edits here are lost.", ""]


def board_text(root: Path, prof: Any, team: str, topics: list[Topic]) -> str:
    base, out = root / team, _head(f"Board — {team}", "All topics by column.")
    broken = [t for t in topics if t.team == team and t.error]
    if broken:
        out += ["## Not readable", "", *(f"- {t.folder.name}: {t.error}" for t in broken), ""]
    for col in COLUMNS[:-1]:
        rows = []
        for t in topics:
            if t.team == team and not t.error and t.column == col:
                prs = "".join(f" · {pr_link(prof, p)}" for p in t.prs)
                rows.append(f"- {headline(t)}{prs} · [status]({_rel(root, base, t.path)})")
        out += [f"## {col} ({len(rows)})", "", *rows, *([""] if rows else [])]
    done = finished(root, team, topics)
    out += [f"## Done ({len(done)})", ""]
    for d in done[:DONE_SHOWN]:
        out.append(f"- {d.closed or '—'} [{d.id}] {d.slug}" + (f" — {d.result}" if d.result else "")
                   + (f" · [note]({_rel(root, base, d.path)})" if d.path else ""))
    if len(done) > DONE_SHOWN:
        out += ["", f"{len(done) - DONE_SHOWN} more: `hq.py list {team} --done`"]
    return "\n".join(out).rstrip("\n") + "\n"


def resume_text(root: Path, prof: Any, team: str, topics: list[Topic]) -> str:
    base, out = root / team, _head(f"Resume — {team}", "Where a fresh session picks up.")
    running = [t for t in topics if t.team == team and t.is_open]
    for t in running:
        step = f", step {t.text('step')}" if t.text("step") else ""
        out += [f"## {t.id} {t.slug} — {t.column}{step}", "", f"- {t.text('title') or t.slug} · updated {t.text('updated')}"]
        if t.text("waiting"):
            out.append(f"- **Waiting on {prof.owner}:** {t.text('waiting')}")
        out.append(f"- **Next:** {t.text('next') or '—'}")
        if t.prs:
            out.append("- PR: " + ", ".join(pr_link(prof, p) for p in t.prs))
        if t.body.strip():
            out.append(f"- [Handover note]({_rel(root, base, t.path)})")
        out.append("")
    if not running:
        out += ["_No active topics._", ""]
    open_ends = follow_ups(root, team)
    if open_ends:
        out += [f"## Open follow-ups ({len(open_ends)})", "",
                *(f"- {text} ([{tid}]({_rel(root, base, p)}))" for tid, text, p in open_ends)]
    return "\n".join(out).rstrip("\n") + "\n"


def desk_text(root: Path, prof: Any, topics: list[Topic]) -> str:
    out = _head("Desk", f"What waits on {prof.owner}.")
    asks = [t for t in topics if t.is_open and (t.text("waiting") or t.column == "Decision")]
    reviews = [t for t in topics if t.is_open and t.column == "Review" and t not in asks]
    for label, rows in (("Decision needed", asks), ("Review / approval", reviews)):
        out += [f"## {label} ({len(rows)})", ""]
        for t in rows:
            doc = next((d for d in DESK_DOCS if (t.folder / d).is_file()), None)
            out.append(f"- **{t.team}** {headline(t)}" + (f" — **{t.text('waiting')}**" if t.text("waiting") else "")
                       + "".join(f" · {pr_link(prof, p)}" for p in t.prs)
                       + (f" · [{doc[:-3]}]({_rel(root, root, t.folder / doc)})" if doc else ""))
        out += [*(["- nothing"] if not rows else []), ""]
    return "\n".join(out).rstrip("\n") + "\n"


def _signature(root: Path) -> list[tuple[str, int, int]]:
    out = []
    for t in TEAMS:
        for p in [*(root / t / "topics").glob(f"*/{STATUS}"), *(root / t / "archive").glob("*.md")]:
            try:
                s = p.stat()
            except FileNotFoundError:
                continue
            out.append((str(p), s.st_mtime_ns, s.st_size))
    return sorted(out)


def write_views(root: Path, prof: Any) -> list[Path]:
    """Rewrite board.md, resume.md and Desk.md. When a topic changes meanwhile, once more, so that the last of several
    parallel calls leaves the complete picture."""
    require_migrated(root)
    if prof.work_git:
        ignore_views(root)
    for _ in range(20):
        before = _signature(root)
        topics = load(root)
        for team in TEAMS:
            if (root / team).is_dir():
                write_text(root / team / "board.md", board_text(root, prof, team, topics))
                write_text(root / team / "resume.md", resume_text(root, prof, team, topics))
        write_text(root / "Desk.md", desk_text(root, prof, topics))
        if _signature(root) == before:
            break
    return [root / v for v in VIEWS if (root / v).is_file()]


def ignore_views(root: Path) -> None:
    """Keep the views and the reservation files out of git."""
    path = root / ".gitignore"
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    have = {line.strip() for line in text.splitlines()}
    missing = [line for line in ("/Desk.md", "/*/board.md", "/*/resume.md", "/*/topics/.*.reserved", ".*.tmp") if line not in have]
    if missing:
        head = "" if not text else text.rstrip("\n") + "\n\n"
        write_text(path, head + "# generated by hq.py from the topics' status.md\n" + "\n".join(missing) + "\n")


# ---------------------------------------------------------------- before 0.5

def is_view(path: Path) -> bool:
    return GENERATED in path.read_text(encoding="utf-8", errors="replace")[:200]


def unmigrated(root: Path) -> list[Path]:
    """board.md and resume.md with content that somebody wrote by hand (kept by versions before 0.5)."""
    out = []
    for team in TEAMS:
        for name, content in (("board.md", r"(?m)^- \["), ("resume.md", r"(?m)^(## |[-*] )")):
            p = root / team / name
            if p.is_file() and not is_view(p) and re.search(content, p.read_text(encoding="utf-8", errors="replace")):
                out.append(p)
    return out


def require_migrated(root: Path) -> None:
    old = unmigrated(root)
    if old:
        raise TopicError(f"{', '.join(os.path.relpath(p, root) for p in old)} still hold(s) the state of a version before "
                         "0.5. Nothing was changed. First: hq.py migrate --dry-run, then hq.py migrate")
