"""migrate.py — `hq.py migrate`: move a work root from before 0.5 to one status.md per topic. Python >= 3.9, stdlib only.

Nothing is deleted or overwritten: each open board line becomes a status.md, the old board.md and resume.md stay as
board-old.md and resume-old.md, the team timelog.md stays where it is. Can be run again after an interruption.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
from pathlib import Path
from typing import Any, Optional

import topics as T

ITEM_RE = re.compile(r"^- \[([A-Z][A-Z0-9]*-\d{3,})\]\s*(.*)$")
PR_RE = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)")


def heading_column(heading: str) -> Optional[str]:
    """`Review (Alex)` counts as Review; None for a heading that is no column."""
    h = heading.strip().lower()
    return next((c for c in T.COLUMNS if h == c.lower() or h.startswith((c.lower() + " ", c.lower() + "("))), None)


def parse_board(text: str) -> list[tuple[str, Optional[str], str]]:
    """[(ID, column or None, text of the line)] in file order."""
    out, column = [], None
    for line in text.splitlines():
        if line.startswith("## "):
            column = heading_column(line[3:])
        m = ITEM_RE.match(line)
        if m:
            out.append((m.group(1), column, m.group(2).strip()))
    return out


def fields_of(prof: Any, text: str) -> tuple[str, str, list[str]]:
    """(slug, title, PRs) of a board line `<slug> — <text>`."""
    m = re.match(r"([a-z0-9][a-z0-9._-]*)(?:\s*[—·:]\s*|\s+-\s+|\s*$)(.*)$", text)
    slug, title = (m.group(1), m.group(2)) if m else ("", text)
    keys = {r["github"]: r["key"] for r in prof.repos if r.get("github")}
    prs = list(dict.fromkeys(f"{keys.get(repo, repo)}#{nr}" for repo, nr in PR_RE.findall(text)))
    title = re.sub(r"\[([^\]]*)\]\(" + PR_RE.pattern + r"[^)]*\)", r"\1", title)
    title = re.sub(r"\(?" + PR_RE.pattern + r"[^\s)]*\)?", "", title)
    return slug, " ".join(title.split()).strip(" ·—"), prs


def slugify(text: str) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", text.lower())[:5]) or "topic"


def loop_step(prof: Any, tid: str) -> dict[str, str]:
    try:
        st = json.loads((prof.state_dir / "loop" / f"{tid}.json").read_text(encoding="utf-8"))
        return {"flow": st["flow"], "step": st["node"]}
    except (OSError, ValueError, KeyError):
        return {}


def last_change(folder: Path) -> str:
    """Last entry of the topic's timelog, else the newest file in its folder."""
    log = folder / "timelog.md"
    found = re.findall(r"(?m)^- (\d{4}-\d{2}-\d{2} \d{2}:\d{2}) ", log.read_text(encoding="utf-8")) if log.is_file() else []
    if found:
        return max(found)
    times = [p.stat().st_mtime for p in folder.rglob("*") if p.is_file()] if folder.is_dir() else []
    return dt.datetime.fromtimestamp(max(times)).strftime("%Y-%m-%d %H:%M") if times else T.stamp()


def free_name(path: Path) -> Path:
    """board-old.md, or board-old-2.md … when that exists."""
    out, n = path.with_name(f"{path.stem}-old{path.suffix}"), 2
    while out.exists():
        out, n = path.with_name(f"{path.stem}-old-{n}{path.suffix}"), n + 1
    return out


def plan(root: Path, prof: Any, team: str) -> tuple[list[tuple[Path, dict[str, Any]]], list[str]]:
    """([(topic folder, fields of its new status.md)], things a person should look at)"""
    tdir, notes = root / team, []
    board = tdir / "board.md"
    lines = parse_board(board.read_text(encoding="utf-8")) if board.is_file() and not T.is_view(board) else []
    folders: dict[str, list[Path]] = {}
    for d in sorted((tdir / "topics").glob("*")):
        m = T.NAME_RE.match(d.name)
        if m and d.is_dir():
            folders.setdefault(m.group(1), []).append(d)
    for tid, ds in folders.items():
        if len(ds) > 1:
            notes.append(f"{tid}: several folders ({', '.join(d.name for d in ds)}). Rename all but one to a free ID")

    found: dict[str, list[tuple[str, str]]] = {}
    for tid, column, text in lines:
        if column is None:
            notes.append(f"{tid}: stands under a heading that is no column, goes to Backlog")
        found.setdefault(tid, []).append((column or "Backlog", text))

    out = []
    for tid, rows in found.items():
        named = {d.name[len(tid) + 1:] for d in folders.get(tid, [])}
        own = [r for r in rows if fields_of(prof, r[1])[0] in named]
        if own and len(own) < len(rows):  # one ID, two topics: the folder says which one is meant
            notes.append(f"{tid}: is used for another topic too, only the line of {folders[tid][0].name} was taken")
            rows = own
        column, text = max(rows, key=lambda r: T.COLUMNS.index(r[0]))
        if len(rows) > 1:
            where = ", ".join(f"{c} ({fields_of(prof, t)[0] or t[:30]})" for c, t in rows)
            notes.append(f"{tid}: {len(rows)} lines on the board: {where}. Took {column}")
        archived = (tdir / "archive").is_dir() and any((tdir / "archive").glob(f"{tid}-*.md"))
        have = folders.get(tid, [])
        if not have and archived:
            if column != "Done":
                notes.append(f"{tid}: on the board in {column}, but archived and without a folder. Stays archived")
            continue
        if not have and column == "Done":
            notes.append(f"{tid}: done, but neither archived nor a folder. Its line stays in the old board only")
            continue
        slug, title, prs = fields_of(prof, text)
        folder = have[0] if have else tdir / "topics" / f"{tid}-{slug or slugify(title)}"
        out.append((folder, {"title": title or folder.name[len(tid) + 1:], "column": column, "prs": prs, **loop_step(prof, tid)}))
    for tid, ds in folders.items():
        if tid not in found and not (ds[0] / T.STATUS).is_file():
            notes.append(f"{tid}: has a folder but no line on the board, goes to Backlog")
            out.append((ds[0], {"title": ds[0].name[len(tid) + 1:], "column": "Backlog", **loop_step(prof, tid)}))
    return [(d, {**f, "updated": last_change(d)}) for d, f in out if not (d / T.STATUS).is_file()], notes


def run(root: Path, prof: Any, dry: bool) -> list[str]:
    out = []
    old = [p for t in T.TEAMS for p in (root / t / "board.md", root / t / "resume.md") if p.is_file() and not T.is_view(p)]
    plans = {t: plan(root, prof, t) for t in T.TEAMS if (root / t).is_dir()}
    for team, (new, notes) in plans.items():
        out.append(f"{team}: {len(new)} topic(s) get a {T.STATUS}")
        for folder, fields in new:
            out.append(f"  {fields['column']:<12} {folder.name}" + (f"  step {fields['step']}" if fields.get("step") else "")
                       + ("" if folder.is_dir() else "  (new folder)"))
        out += [f"  ! {n}" for n in notes]
    keep = [p for p in old if p in T.unmigrated(root)]
    out += [f"{os.path.relpath(p, root)} stays as {free_name(p).name}" for p in keep]
    if dry:
        return [*out, "Dry run, nothing was written. Go: hq.py migrate"]
    for new, _ in plans.values():
        for folder, fields in new:
            folder.mkdir(parents=True, exist_ok=True)
            T.save(T.Topic(folder.parent.parent.name, folder), **fields)
    for p in keep:
        p.rename(free_name(p))
    T.write_views(root, prof)
    out.append("Done. board.md, resume.md and Desk.md are generated from now on.")
    if any(p.name == "resume.md" for p in keep):
        out.append("Left to do once: go through resume-old.md. Open questions: hq.py set <ID> --waiting, next steps: --next, "
                   "what remains of finished topics: `- [ ]` lines under `## Follow-ups` in the archive notes.")
    return out
