#!/usr/bin/env python3
"""Look up and maintain a knowledge base vault and its Feature Atlas.

  atlas.py [--profile P] find <terms...> [--area A] [--limit N] [--cards-only|--notes-only] [--no-stale] [--work]
  atlas.py ... owner <file-or-dir...> [--no-stale]      which feature cards cover these files
  atlas.py ... deps <card title> [--no-stale]           what a feature depends on and what depends on it
  atlas.py ... stale [titles...] [--area A] [--fetch]   cards whose code changed since the commit they were written at
  atlas.py ... marked                                   cards that are not `status: verified`
  atlas.py ... mark-stale --repo KEY (--pr N | --range A..B | --files F...) [--reason T] [--dry-run]
  atlas.py ... index                                    rebuild the atlas index (.index/atlas.json + generated notes)
  atlas.py ... init [--vault-root PATH] [--atlas-dir DIR]   add [kb] to the profile if missing, scaffold the vault

Configuration comes from the agent-hq profile (`.agent-hq/profile.toml`): [kb].root (vault root), [kb].atlas_dir,
[work].root (the working-state zone, skipped by `find` unless --work) and [[repos]] (key, path, base, github).
Profile discovery: --profile PATH -> env AGENT_HQ_PROFILE -> walk up from the current folder.

Stale checks compare each card's commit with `<remote>/<base>` of the local clone as last fetched (falls back to the
local `<base>` branch when there is no remote branch); `stale --fetch` updates the clones first.
Python >= 3.9, standard library only (TOML via tomllib, tomli or the bundled _toml.py fallback).
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _toml  # noqa: E402  (tomllib, tomli or the built-in fallback parser)

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_VAULT = PLUGIN_ROOT / "templates" / "vault"
TEMPLATE_ATLAS_DIR = "Product/Feature Atlas"  # where the atlas lives inside templates/vault
DEFAULT_ATLAS_DIR = "Product/Feature Atlas"
INDEX_DIR = ".index"
ENTRY_NOTE = "Feature Atlas.md"
ALL_FEATURES = "Feature Atlas - All Features.md"
TEMPLATES_ZONE = "Meta/Templates"
VERIFIED = {"verified", "active"}  # `active` is the older spelling of `verified`
AREAS_START, AREAS_END = "<!-- atlas:areas:start -->", "<!-- atlas:areas:end -->"


# ---------------------------------------------------------------------------------------------------------------------
# Profile


@dataclass
class Repo:
    key: str
    path: Path
    rel: str
    base: str
    github: str
    remote: str


@dataclass
class Config:
    profile: Path
    project_root: Path
    vault: Path | None
    atlas_dir: str
    work_root: Path | None
    repos: dict[str, Repo]
    aliases: dict[str, str]
    exclude: list[str] = field(default_factory=list)

    @property
    def atlas(self) -> Path:
        assert self.vault is not None
        return self.vault / self.atlas_dir

    @property
    def index_dir(self) -> Path:
        return self.atlas / INDEX_DIR


def find_profile(arg: str | None) -> Path:
    if arg:
        p = Path(arg).expanduser()
    elif os.environ.get("AGENT_HQ_PROFILE"):
        p = Path(os.environ["AGENT_HQ_PROFILE"]).expanduser()
    else:
        cwd = Path.cwd()
        p = next((c / ".agent-hq" / "profile.toml" for c in [cwd, *cwd.parents]
                  if (c / ".agent-hq" / "profile.toml").is_file()), None)
        if p is None:
            sys.exit("no .agent-hq/profile.toml found from the current folder upwards; pass --profile or set "
                     "AGENT_HQ_PROFILE (run the agent-hq init skill first)")
    if not p.is_file():
        sys.exit(f"profile not found: {p}")
    return p.resolve()


def load_config(profile_arg: str | None, need_kb: bool = True) -> Config:
    prof = find_profile(profile_arg)
    try:
        data = _toml.loads(prof.read_text(encoding="utf-8"))
    except _toml.TOMLDecodeError as e:
        sys.exit(f"{prof}: invalid TOML: {e}")
    root = prof.parent.parent
    kb = data.get("kb") or {}
    vault = (root / kb["root"]).resolve() if kb.get("root") else None
    if need_kb and vault is None:
        sys.exit(f"{prof} has no [kb] root: run the kb-vault-init skill (`atlas.py init --vault-root PATH`)")
    work = (data.get("work") or {}).get("root")
    repos, aliases = {}, {}
    for r in data.get("repos") or []:
        if not r.get("key") or not r.get("path"):
            continue
        rel = Path(r["path"]).as_posix().strip("/") or "."
        repo = Repo(r["key"], (root / rel).resolve(), rel, r.get("base") or "main", r.get("github") or "",
                    r.get("remote") or "origin")
        repos[repo.key] = repo
        for alias in (repo.key, Path(rel).name, repo.github.rsplit("/", 1)[-1]):
            if alias and alias != ".":
                aliases.setdefault(alias, repo.key)
    return Config(prof, root, vault, (kb.get("atlas_dir") or DEFAULT_ATLAS_DIR).strip("/"),
                  (root / work).resolve() if work else None, repos, aliases, list(kb.get("exclude") or []))


def toml_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)  # JSON string escapes are valid TOML basic-string escapes


# ---------------------------------------------------------------------------------------------------------------------
# Frontmatter (the flat YAML subset the card spec uses: scalars, inline/block lists, inline/block maps)


def _scalar(v: str) -> str:
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
        return v[1:-1]
    return v


def _strip_comment(v: str) -> str:
    v = v.strip()
    if not v:
        return v
    if v[0] in "[{":
        close = "]" if v[0] == "[" else "}"
        return v[: v.rfind(close) + 1] if close in v else v
    if v[0] in "'\"":
        end = v.find(v[0], 1)
        return v[: end + 1] if end > 0 else v
    return re.split(r"\s+#", v, maxsplit=1)[0].strip()


def _split_top(inner: str) -> list[str]:
    parts, buf, quote = [], [], None
    for ch in inner:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
            buf.append(ch)
        elif ch == ",":
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    return [p.strip() for p in parts if p.strip()]


def _value(v: str):
    if v.startswith("[") and v.endswith("]"):
        return [_scalar(x) for x in _split_top(v[1:-1])]
    if v.startswith("{") and v.endswith("}"):
        out = {}
        for pair in _split_top(v[1:-1]):
            k, _, val = pair.partition(":")
            if k.strip():
                out[_scalar(k)] = _scalar(val)
        return out
    return _scalar(v)


def frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    fm: dict = {}
    key = None
    for line in text[3:end].splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[:1] not in " \t":
            m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
            key = m.group(1) if m else None
            if m:
                fm[key] = _value(_strip_comment(m.group(2)))
            continue
        if key is None:
            continue
        s = line.strip()
        if s == "-" or s.startswith("- "):
            if not isinstance(fm.get(key), list):
                fm[key] = []
            fm[key].append(_scalar(_strip_comment(s[1:])))
        else:
            m = re.match(r"^([\w.-]+):\s*(.*)$", s)
            if m:
                if not isinstance(fm.get(key), dict):
                    fm[key] = {}
                fm[key][m.group(1)] = _scalar(_strip_comment(m.group(2)))
    return fm, text[end + 4:]


def as_list(x) -> list:
    if isinstance(x, list):
        return [str(v) for v in x if str(v).strip()]
    if isinstance(x, str) and x.strip():
        return [x]
    return []


def dep_title(s: str) -> str:
    """Card title a depends_on entry points at: plain title, [[wiki link]] or [text](path.md)."""
    s = s.strip()
    m = re.match(r"^\[\[([^\]|#]+)", s)
    if m:
        return m.group(1).split("/")[-1].strip()
    m = re.match(r"^\[([^\]]*)\]\(<?([^)>]*)>?\)", s)
    if m:
        target = unquote(m.group(2)).split("#")[0]
        return Path(target).stem if target.endswith(".md") else m.group(1).strip()
    return s


# ---------------------------------------------------------------------------------------------------------------------
# Cards


def card_commits(fm: dict, cfg: Config) -> dict[str, str]:
    out = {}
    raw = fm.get("commits")
    if isinstance(raw, dict):
        for k, v in raw.items():
            if k in cfg.aliases and v:
                out[cfg.aliases[k]] = v
    for alias, key in cfg.aliases.items():  # older cards: one `<repo>_commit` field per repo
        v = fm.get(f"{alias}_commit")
        if isinstance(v, str) and v and key not in out:
            out[key] = v
    return out


def baseline(cfg: Config) -> dict[str, str]:
    """Commits the atlas was first written at (frontmatter `commits` of the entry note); fallback for cards."""
    p = cfg.atlas / ENTRY_NOTE
    return card_commits(frontmatter(p.read_text(encoding="utf-8", errors="replace"))[0], cfg) if p.exists() else {}


def scan(cfg: Config) -> dict:
    atlas = cfg.atlas
    if not atlas.is_dir():
        sys.exit(f"atlas folder missing: {atlas} (run `atlas.py init`)")
    keys = "|".join(re.escape(a) for a in sorted(cfg.aliases, key=len, reverse=True)) or r"[\w-]+"
    ev_re = re.compile(rf"(?<![\w-])(?:{keys}):[^\s`:]+:\d+")
    cards, areas, problems = [], {}, []
    for p in sorted(atlas.rglob("*.md")):
        rel = p.relative_to(atlas)
        if len(rel.parts) < 2 or any(x.startswith(".") for x in rel.parts):
            continue  # entry note, generated notes and Findings sit at the atlas root
        text = p.read_text(encoding="utf-8", errors="replace")
        fm, body = frontmatter(text)
        area = str(fm.get("area") or rel.parts[0])
        vrel = p.relative_to(cfg.vault).as_posix()
        if fm.get("type") == "feature-area" or p.stem.startswith("Area - "):
            areas[area] = {"note": p.stem, "path": vrel}
            continue
        if fm.get("type") != "feature":
            problems.append(f"{rel.as_posix()}: no 'type: feature' frontmatter")
        summary = next((m.group(1).strip() for m in [re.search(r"^>\s*(.+)$", body, re.M)] if m), "")
        deps = as_list(fm.get("depends_on"))
        cards.append({
            "title": p.stem, "area": area, "path": vrel, "atlas_path": rel.as_posix(),
            "status": str(fm.get("status") or "?"), "maturity": str(fm.get("maturity") or "?"),
            "verified": str(fm.get("verified") or ""), "summary": summary,
            "repositories": as_list(fm.get("repositories")), "flags": as_list(fm.get("flags")),
            "roles": as_list(fm.get("roles")), "routes": as_list(fm.get("routes")),
            "endpoints": as_list(fm.get("endpoints")), "depends_on": deps, "depends": [dep_title(d) for d in deps],
            "code_paths": as_list(fm.get("code_paths")), "commits": card_commits(fm, cfg),
            "stale_since": str(fm.get("stale_since") or ""), "stale_reason": str(fm.get("stale_reason") or ""),
            "evidence_refs": len(ev_re.findall(text)), "has_verification": "## Verification" in text,
            "has_invariants": "## Invariants" in text,
        })
    return {"baseline": baseline(cfg), "areas": areas, "cards": cards, "problems": problems}


def code_paths(card: dict, cfg: Config):
    """Yield (Repo, path without trailing slash) for each code path of a card."""
    for cp in card.get("code_paths", []):
        name, _, path = cp.partition(":")
        path = path.split(":")[0].strip().strip("/")
        if name in cfg.aliases and path:
            yield cfg.repos[cfg.aliases[name]], path


def is_verified(card: dict) -> bool:
    return card.get("status") in VERIFIED


# ---------------------------------------------------------------------------------------------------------------------
# Git


def git(repo: Repo, *args: str) -> list[str] | None:
    r = subprocess.run(["git", "-C", str(repo.path), *args], capture_output=True, text=True)
    return r.stdout.strip().splitlines() if r.returncode == 0 else None


_HEADS: dict[str, str | None] = {}


def head_ref(repo: Repo) -> str | None:
    if repo.key not in _HEADS:
        _HEADS[repo.key] = next((c for c in (f"{repo.remote}/{repo.base}", repo.base)
                                 if git(repo, "rev-parse", "--verify", "--quiet", f"{c}^{{commit}}") is not None), None)
    return _HEADS[repo.key]


def changes(card: dict, cfg: Config, base_commits: dict) -> list[str] | None:
    """Files under the card's code paths changed between its commit and the head. None = cannot tell."""
    changed, ok = set(), False
    for repo, path in code_paths(card, cfg):
        base, head = card["commits"].get(repo.key) or base_commits.get(repo.key), head_ref(repo)
        out = git(repo, "diff", "--name-only", f"{base}..{head}", "--", path) if base and head else None
        if out is not None:
            ok = True
            changed.update(f"{repo.key}:{f}" for f in out)
    return sorted(changed) if ok else None


def head_note(cfg: Config) -> str:
    parts = []
    for repo in cfg.repos.values():
        head = head_ref(repo)
        d = git(repo, "log", "-1", "--format=%cs", head) if head else None
        parts.append(f"{repo.key} {head or repo.base + ' (missing)'} ({d[0] if d else 'unknown'})")
    return "compared with " + ", ".join(parts) + " as last fetched"


# ---------------------------------------------------------------------------------------------------------------------
# Output helpers


def flag(card: dict, cfg: Config, base_commits: dict, check: bool) -> str:
    marks = [] if is_verified(card) else [f"status {card.get('status')}"]
    if check:
        ch = changes(card, cfg, base_commits)
        marks.append("code state unknown" if ch is None else
                     f"CODE CHANGED since card ({len(ch)} files)" if ch else "code unchanged")
    return "; ".join(marks)


def show(card: dict, cfg: Config, base_commits: dict, check: bool, extra: str = "") -> None:
    print(f"- {card['title']}  [{card['area']} · {card.get('maturity')}]  {flag(card, cfg, base_commits, check)}{extra}")
    s = card.get("summary") or ""
    print(f"    {s[:260]}{'…' if len(s) > 260 else ''}")
    print(f"    {card['path']}")


def tokens(words: list[str]) -> list[str]:
    return [t for w in words for t in re.split(r"\s+", w.lower()) if t]


def resolve(cards: list[dict], title: str) -> dict:
    t = dep_title(title).lower()
    exact = [c for c in cards if c["title"].lower() == t]
    if exact:
        return exact[0]
    part = [c for c in cards if t in c["title"].lower()]
    if len(part) == 1:
        return part[0]
    if not part:
        sys.exit(f"no card title contains '{title}'. Try: atlas.py find {title}")
    print(f"'{title}' matches {len(part)} cards, name one exactly:")
    for c in part[:25]:
        print(f"  {c['title']}  [{c['area']}]")
    sys.exit(2)


# ---------------------------------------------------------------------------------------------------------------------
# Commands


def excluded_prefixes(cfg: Config, work: bool) -> list[str]:
    out = [TEMPLATES_ZONE + "/", *[e.strip("/") + "/" for e in cfg.exclude]]
    if cfg.work_root and not work:
        try:
            out.append(cfg.work_root.relative_to(cfg.vault).as_posix() + "/")
        except ValueError:
            pass  # work root lies outside the vault: nothing to skip
    return out


def cmd_find(a, cfg: Config) -> None:
    data, toks = scan(cfg), tokens(a.terms)
    base_commits = data["baseline"]
    if not a.notes_only:
        scored = []
        for c in data["cards"]:
            if a.area and c["area"].lower() != a.area.lower():
                continue
            title, summ, area = c["title"].lower(), c["summary"].lower(), c["area"].lower()
            tech = " ".join(" ".join(c[k]) for k in ("routes", "endpoints", "flags", "code_paths")).lower()
            score = sum(6 * (t in title) + 3 * (t in tech) + 2 * (t in summ) + (t in area) for t in toks)
            if score:
                every = all(t in title or t in summ or t in tech or t in area for t in toks)
                scored.append((every, score, c))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        print(f"## Feature Atlas cards ({len(scored)} match, showing {min(a.limit, len(scored))})")
        for _, _, c in scored[: a.limit]:
            show(c, cfg, base_commits, not a.no_stale)
        if scored and not a.no_stale:
            print(f"  ({head_note(cfg)})")
    if not a.cards_only:
        skip = excluded_prefixes(cfg, a.work)
        atlas_rel = cfg.atlas_dir + "/"
        notes = []
        for p in cfg.vault.rglob("*.md"):
            rel = p.relative_to(cfg.vault).as_posix()
            if any(x.startswith(".") for x in Path(rel).parts) or rel.startswith(tuple(skip)):
                continue
            if rel.startswith(atlas_rel) and ("/" in rel[len(atlas_rel):] or p.name == ALL_FEATURES):
                continue  # cards are searched above; generated notes are noise
            text = p.read_text(encoding="utf-8", errors="replace")
            low, name = text.lower(), p.stem.lower()
            score = sum(5 * (t in name) + min(low.count(t), 5) for t in toks)
            if score and all(t in low or t in name for t in toks):
                fm = frontmatter(text)[0]
                meta = {k: fm[k] for k in ("type", "status", "verified", "updated", "version")
                        if isinstance(fm.get(k), str) and fm[k]}
                line = next((ln.strip() for ln in text.splitlines() if any(t in ln.lower() for t in toks)
                             and not ln.startswith(("---", "tags", "  -"))), "")
                notes.append((score, rel, meta, line))
        notes.sort(key=lambda x: (-x[0], x[1]))
        print(f"\n## Other vault notes ({len(notes)} match, showing {min(a.limit, len(notes))})")
        for _, rel, meta, line in notes[: a.limit]:
            print(f"- {rel}  [{', '.join(f'{k} {v}' for k, v in meta.items())}]")
            if line:
                print(f"    {line[:200]}")


def normalise(cfg: Config, arg: str) -> tuple[Repo | None, str]:
    """-> (Repo or None, path in repo). Accepts key:path, <repo folder>/path, absolute paths, bare paths."""
    s = arg.strip()
    p = Path(s).expanduser()
    if p.is_absolute():
        p = p.resolve()
        for repo in sorted(cfg.repos.values(), key=lambda r: len(str(r.path)), reverse=True):
            if p == repo.path or repo.path in p.parents:
                return repo, p.relative_to(repo.path).as_posix().strip("/")
        if cfg.project_root in p.parents:
            s = p.relative_to(cfg.project_root).as_posix()
    while s.startswith("./"):
        s = s[2:]
    m = re.match(r"^([\w.-]+):(.+)$", s)
    if m and m.group(1) in cfg.aliases:
        return cfg.repos[cfg.aliases[m.group(1)]], m.group(2).split(":")[0].strip().strip("/")
    for repo in sorted(cfg.repos.values(), key=lambda r: len(r.rel), reverse=True):
        if repo.rel != "." and s.startswith(repo.rel + "/"):
            return repo, s[len(repo.rel) + 1:].strip("/")
    head, _, rest = s.partition("/")
    if head in cfg.aliases and rest:
        return cfg.repos[cfg.aliases[head]], rest.strip("/")
    return None, s.strip("/")


def owners(cards: list[dict], cfg: Config, repo: Repo | None, path: str) -> list[tuple]:
    """Cards covering a file or directory, most specific first: (specificity, kind, code path, card)."""
    out = []
    for c in cards:
        best = None
        for r, cp in code_paths(c, cfg):
            if repo and r.key != repo.key:
                continue
            if path == cp or path.startswith(cp + "/"):
                kind = "covers"
            elif cp.startswith(path + "/"):
                kind = "inside"
            else:
                continue
            cand = (len(cp) if kind == "covers" else 0, kind, f"{r.key}:{cp}")
            best = max(best, cand) if best else cand
        if best:
            out.append((best[0], best[1], best[2], c))
    out.sort(key=lambda x: x[0], reverse=True)
    return out


_RENAMES: dict[str, dict[str, str]] = {}


def renamed_from(repo: Repo, path: str, since: str | None) -> str | None:
    """Path this file or folder had at `since`, if it was moved since (new path -> old path)."""
    if repo.key not in _RENAMES:
        head = head_ref(repo)
        out = git(repo, "diff", "-M", "--relative", "--name-status", f"{since}..{head}") if since and head else None
        _RENAMES[repo.key] = {ln.split("\t")[2]: ln.split("\t")[1] for ln in out or []
                              if ln.startswith("R") and ln.count("\t") == 2}
    moved = _RENAMES[repo.key]
    if path in moved:
        return moved[path]
    for new, old in moved.items():  # a moved folder: map by the common tail
        if new.startswith(path + "/"):
            tail = new[len(path):]
            if old.endswith(tail):
                return old[: -len(tail)]
    return None


def oldest_commit(repo: Repo, data: dict) -> str | None:
    """Rename detection starts at the baseline commit, else at the oldest commit a card names."""
    if data["baseline"].get(repo.key):
        return data["baseline"][repo.key]
    shas = {c["commits"][repo.key] for c in data["cards"] if c["commits"].get(repo.key)}
    dated = []
    for sha in shas:
        d = git(repo, "log", "-1", "--format=%ct", sha)
        if d:
            dated.append((int(d[0]), sha))
    return min(dated)[1] if dated else None


def cmd_owner(a, cfg: Config) -> None:
    data = scan(cfg)
    cards, base_commits = data["cards"], data["baseline"]
    for arg in a.paths:
        repo, path = normalise(cfg, arg)
        res = owners(cards, cfg, repo, path)
        note = ""
        if not res:
            for r in [repo] if repo else list(cfg.repos.values()):
                old = renamed_from(r, path, oldest_commit(r, data))
                if old:
                    res, note = owners(cards, cfg, r, old), f", moved since the atlas was written, was {r.key}:{old}"
                    break
        print(f"## {arg}  ({len(res)} cards{note})")
        for _, kind, cp, c in res[: a.limit]:
            show(c, cfg, base_commits, not a.no_stale,
                 f"  <- {'covers it via' if kind == 'covers' else 'lies inside it:'} {cp}")
        if not res:
            print("  no card lists this path (tests, configuration and generated files are usually not carded; "
                  "a new feature may need a card)")
    if not a.no_stale:
        print(f"({head_note(cfg)})")


def cmd_deps(a, cfg: Config) -> None:
    data = scan(cfg)
    cards = data["cards"]
    card = resolve(cards, " ".join(a.title))
    by_title = {c["title"].lower(): c for c in cards}
    area_notes = {v["note"].lower() for v in data["areas"].values()}
    show(card, cfg, data["baseline"], not a.no_stale)
    if card["flags"]:
        print(f"    flags: {', '.join(card['flags'])}")
    print("\n## Depends on")
    for d in card["depends"]:
        c = by_title.get(d.lower())
        kind = "area note" if d.lower() in area_notes else "not a card"
        print(f"- {d}" + (f"  [{c['area']}]  {flag(c, cfg, data['baseline'], False)}" if c else f"  ({kind})"))
    used = [c for c in cards if card["title"].lower() in (d.lower() for d in c["depends"])]
    print(f"\n## Used by ({len(used)} cards name it in depends_on)")
    for c in sorted(used, key=lambda c: (c["area"], c["title"])):
        print(f"- {c['title']}  [{c['area']}]")
    print("\nNote: dependencies across areas are often written as the other area's overview note, "
          "so this list is a lower bound.")


def cmd_stale(a, cfg: Config) -> None:
    if a.fetch:
        for repo in cfg.repos.values():
            git(repo, "fetch", "--quiet", repo.remote)
        _HEADS.clear()
    data = scan(cfg)
    cards = [resolve(data["cards"], t) for t in a.titles] if a.titles else \
        [c for c in data["cards"] if not a.area or c["area"].lower() == a.area.lower()]
    stale, clean, unknown = [], 0, 0
    for c in cards:
        ch = changes(c, cfg, data["baseline"])
        if ch is None:
            unknown += 1
        elif ch:
            stale.append((len(ch), c, ch))
        else:
            clean += 1
    for n, c, ch in sorted(stale, key=lambda x: x[0], reverse=True):
        print(f"{n:4d}  {c['area']} / {c['title']}  [status {c['status']}]")
        for f in ch[:5]:
            print(f"        {f}")
        if n > 5:
            print(f"        … {n - 5} more")
    print(f"\ncode changed {len(stale)} · unchanged {clean} · unknown {unknown} · {head_note(cfg)}")


def cmd_marked(a, cfg: Config) -> None:
    rows = [c for c in scan(cfg)["cards"] if not is_verified(c)]
    for c in sorted(rows, key=lambda c: (c["area"], c["title"])):
        since = f" since {c['stale_since']}" if c["stale_since"] else ""
        print(f"- {c['area']} / {c['title']}  [{c['status']}{since}]  {c['stale_reason']}")
    print(f"\n{len(rows)} cards are not verified")


def set_stale(path: Path, date: str, reason: str, dry: bool) -> str:
    text = path.read_text(encoding="utf-8")
    end = text.find("\n---", 3)
    if not text.startswith("---") or end < 0:
        return "no frontmatter"
    fm, rest = text[:end], text[end:]
    old_reason = re.search(r"^stale_reason:\s*\"([^\"]*)\"\s*$", fm, re.M)
    reasons = [r for r in (old_reason.group(1).split("; ") if old_reason else []) if r]
    if reason in reasons and re.search(r"^status:\s*\"?stale\"?\s*$", fm, re.M):
        return "already marked"
    reasons.append(reason.replace('"', "'"))
    since = re.search(r"^stale_since:\s*\"([^\"]*)\"\s*$", fm, re.M)
    fm = re.sub(r"^stale_(since|reason):.*\n?", "", fm, flags=re.M)
    new = f"status: stale\nstale_since: \"{since.group(1) if since else date}\"\nstale_reason: \"{'; '.join(reasons)}\""
    fm, n = re.subn(r"^status:.*$", lambda _: new, fm, count=1, flags=re.M)
    if not n:
        return "no status line"
    if not dry:
        path.write_text(fm.rstrip("\n") + rest, encoding="utf-8")
    return "marked"


def cmd_mark_stale(a, cfg: Config) -> None:
    if a.repo not in cfg.aliases:
        sys.exit(f"unknown repo '{a.repo}'; profile repos: {', '.join(cfg.repos)}")
    repo = cfg.repos[cfg.aliases[a.repo]]
    data = scan(cfg)
    merge_sha, reason = None, a.reason
    if a.pr:
        if not repo.github:
            sys.exit(f"repo {repo.key} has no `github` in the profile; use --range or --files")
        try:
            r = subprocess.run(["gh", "pr", "view", str(a.pr), "-R", repo.github, "--json", "files,mergeCommit,state"],
                               capture_output=True, text=True, timeout=90)
        except FileNotFoundError:
            sys.exit("gh CLI not found; use --range or --files")
        except subprocess.TimeoutExpired:
            sys.exit("gh timed out")
        if r.returncode != 0:
            sys.exit(f"gh failed: {r.stderr.strip()[:300]}")
        d = json.loads(r.stdout)
        if d.get("state") != "MERGED":
            sys.exit(f"PR #{a.pr} is {d.get('state')}, not MERGED: nothing marked")
        files = [f["path"] for f in d.get("files") or []]
        merge_sha = (d.get("mergeCommit") or {}).get("oid")
        # GitHub lists a moved file under its new path only; the old path comes from the merge commit.
        if merge_sha and git(repo, "cat-file", "-e", merge_sha) is None:
            git(repo, "fetch", "--quiet", repo.remote)
        local = git(repo, "diff", "--no-renames", "--name-only", f"{merge_sha}^", merge_sha) if merge_sha else None
        if local is None:
            print("  note: merge commit not in the local clone, old paths of moved files are not covered")
        else:
            files = sorted(set(files) | set(local))
        reason = reason or f"{repo.key} PR #{a.pr}"
    elif a.range:
        files = git(repo, "diff", "--no-renames", "--name-only", a.range)
        if files is None:
            sys.exit(f"cannot diff {a.range} in {repo.path}")
        reason = reason or f"{repo.key} {a.range}"
    else:
        files = []
        for f in a.files:
            r2, p = normalise(cfg, f)
            files.append(p if r2 is None or r2.key == repo.key else f)
        reason = reason or f"{repo.key} files changed"
    hit: dict[str, tuple[dict, list[str]]] = {}
    for f in files:
        for _, kind, _, c in owners(data["cards"], cfg, repo, f):
            if kind == "covers":
                hit.setdefault(c["title"], (c, []))[1].append(f)
    today = datetime.date.today().isoformat()
    marked = 0
    for title, (c, fs) in sorted(hit.items()):
        base = c["commits"].get(repo.key)
        if merge_sha and base and subprocess.run(
                ["git", "-C", str(repo.path), "merge-base", "--is-ancestor", merge_sha, base],
                capture_output=True).returncode == 0:
            print(f"  skip   {title} (card was written after this merge)")
            continue
        res = set_stale(cfg.vault / c["path"], today, reason, a.dry_run)
        marked += res == "marked"
        print(f"  {res:7s}{title}  [{c['area']}]  {len(fs)} files, e.g. {fs[0]}")
    print(f"\n{len(files)} changed files · {len(hit)} cards cover them · {marked} "
          f"{'would be ' if a.dry_run else ''}marked stale ({reason})")
    if marked and not a.dry_run:
        print("index rebuilt: " + build_index(cfg)[0])


# ---------------------------------------------------------------------------------------------------------------------
# Index


def md_link(text: str, target: str) -> str:
    return f"[{text}](<{target}>)"


def build_index(cfg: Config) -> list[str]:
    data = scan(cfg)
    cards, areas = data["cards"], data["areas"]
    esc = lambda s: s.replace("|", "\\|")  # noqa: E731
    cfg.index_dir.mkdir(parents=True, exist_ok=True)
    area_names = sorted({c["area"] for c in cards} | set(areas))
    area_rows = []
    for name in area_names:
        cs = [c for c in cards if c["area"] == name]
        area_rows.append({"area": name, "note": areas.get(name, {}).get("path"), "cards": len(cs),
                          "verified": sum(is_verified(c) for c in cs),
                          "stale": sum(c["status"] == "stale" for c in cs),
                          "draft": sum(c["status"] == "draft" for c in cs)})
    payload = {"generated": datetime.datetime.now().isoformat(timespec="seconds"), "atlas_dir": cfg.atlas_dir,
               "baseline": data["baseline"], "areas": area_rows, "cards": cards}
    (cfg.index_dir / "atlas.json").write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    flat = ["---", "type: index", "status: generated", "tags: [feature-atlas]", "---", "",
            "# Feature Atlas - All Features", "",
            f"Generated by `atlas.py index` from the cards' frontmatter. Do not edit by hand. "
            f"Entry note: {md_link('Feature Atlas', ENTRY_NOTE)}.", "",
            "| Feature | Area | Summary | Maturity | Status | Flags |", "|---|---|---|---|---|---|"]
    for c in sorted(cards, key=lambda c: (c["area"], c["title"])):
        flat.append(f"| {md_link(c['title'], c['atlas_path'])} | {esc(c['area'])} | {esc(c['summary'])} | "
                    f"{c['maturity']} | {c['status']} | {esc(', '.join(c['flags']))} |")
    (cfg.atlas / ALL_FEATURES).write_text("\n".join(flat) + "\n", encoding="utf-8")

    entry = cfg.atlas / ENTRY_NOTE
    if entry.exists():
        text = entry.read_text(encoding="utf-8")
        i, j = text.find(AREAS_START), text.find(AREAS_END)
        if 0 <= i < j:
            rows = ["| Area | Cards | Verified | Stale | Draft |", "|---|---:|---:|---:|---:|"]
            for r in area_rows:
                label = md_link(r["area"], Path(r["note"]).relative_to(cfg.atlas_dir).as_posix()) if r["note"] \
                    else esc(r["area"])
                rows.append(f"| {label} | {r['cards']} | {r['verified']} | {r['stale']} | {r['draft']} |")
            rows.append(f"| **Total** | **{len(cards)}** | **{sum(r['verified'] for r in area_rows)}** | "
                        f"**{sum(r['stale'] for r in area_rows)}** | **{sum(r['draft'] for r in area_rows)}** |")
            entry.write_text(text[: i + len(AREAS_START)] + "\n" + "\n".join(rows) + "\n" + text[j:], encoding="utf-8")

    titles = {c["title"].lower() for c in cards} | {v["note"].lower() for v in areas.values()}
    seen: dict[str, list[str]] = {}
    for c in cards:
        seen.setdefault(c["title"].lower(), []).append(c["area"])
    dups = sorted(t for t, a in seen.items() if len(a) > 1)
    broken = sorted({f"{c['title']} -> {d}" for c in cards for d in c["depends"] if d.lower() not in titles})
    low = sorted(c["title"] for c in cards if c["evidence_refs"] < 5)
    unchecked = sorted(c["title"] for c in cards if is_verified(c) and not c["has_verification"])
    return [
        f"cards {len(cards)} · verified {sum(is_verified(c) for c in cards)} · stale "
        f"{sum(c['status'] == 'stale' for c in cards)} · draft {sum(c['status'] == 'draft' for c in cards)} · "
        f"areas {len(area_names)}",
        f"duplicate titles: {', '.join(dups) or 'none'}",
        f"broken depends_on: {len(broken)}" + (f" ({'; '.join(broken[:10])})" if broken else ""),
        f"low evidence (<5 refs): {', '.join(low[:15]) or 'none'}",
        f"verified without '## Verification': {', '.join(unchecked[:15]) or 'none'}",
        f"problems: {'; '.join(data['problems'][:10]) or 'none'}",
        f"wrote {cfg.index_dir / 'atlas.json'} and {cfg.atlas / ALL_FEATURES}",
    ]


def cmd_index(a, cfg: Config) -> None:
    print("\n".join(build_index(cfg)))


# ---------------------------------------------------------------------------------------------------------------------
# Init (profile [kb] + vault skeleton)


def merge_gitignore(src: Path, dest: Path, dry: bool) -> int:
    have = set(dest.read_text(encoding="utf-8").splitlines())
    add = [ln for ln in src.read_text(encoding="utf-8").splitlines() if ln.strip() and ln not in have]
    if add and not dry:
        text = dest.read_text(encoding="utf-8")
        dest.write_text(text + ("" if text.endswith("\n") or not text else "\n")
                        + "\n# added by kb-vault\n" + "\n".join(add) + "\n", encoding="utf-8")
    return len(add)


def scaffold(cfg: Config, dry: bool) -> tuple[list[str], list[str], int]:
    created, skipped, ignore_lines = [], [], 0
    for src in sorted(TEMPLATE_VAULT.rglob("*")):
        if not src.is_file() or src.name == ".DS_Store":
            continue
        rel = src.relative_to(TEMPLATE_VAULT).as_posix()
        if rel.startswith(TEMPLATE_ATLAS_DIR + "/"):
            rel = cfg.atlas_dir + rel[len(TEMPLATE_ATLAS_DIR):]
        dest = cfg.vault / rel
        if rel == ".gitignore" and dest.exists():
            ignore_lines = merge_gitignore(src, dest, dry)
            continue
        if dest.exists():
            skipped.append(rel)
            continue
        created.append(rel)
        if dry:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        if src.suffix == ".md" and cfg.atlas_dir != TEMPLATE_ATLAS_DIR:
            dest.write_text(src.read_text(encoding="utf-8").replace(TEMPLATE_ATLAS_DIR + "/", cfg.atlas_dir + "/"),
                            encoding="utf-8")
        else:
            shutil.copyfile(src, dest)
    return created, skipped, ignore_lines


def cmd_init(a, profile_arg: str | None) -> None:
    prof = find_profile(profile_arg)
    data = _toml.loads(prof.read_text(encoding="utf-8"))
    kb = data.get("kb")
    if kb is None:
        if not a.vault_root:
            sys.exit(f"{prof} has no [kb] table: pass --vault-root PATH (relative to the project root)")
        block = (f"\n[kb]                             # kb-vault plugin\nroot = {toml_str(a.vault_root)}\n"
                 f"atlas_dir = {toml_str(a.atlas_dir or DEFAULT_ATLAS_DIR)}\n")
        if not a.dry_run:
            text = prof.read_text(encoding="utf-8")
            prof.write_text(text + ("" if text.endswith("\n") else "\n") + block, encoding="utf-8")
        print(f"profile: {'would add' if a.dry_run else 'added'} [kb] root = {a.vault_root!r}")
        if a.dry_run:
            print("(dry run: vault not scaffolded)")
            return
    elif not kb.get("root"):
        sys.exit(f"{prof} has a [kb] table without `root`: add `root = \"<vault folder>\"` to it")
    else:
        print(f"profile: [kb] already present (root = {kb['root']!r}), unchanged")
        if a.vault_root and Path(a.vault_root) != Path(kb["root"]):
            print(f"  note: --vault-root {a.vault_root!r} ignored, the profile wins")
    cfg = load_config(str(prof))
    created, skipped, ignore_lines = scaffold(cfg, a.dry_run)
    verb = "would create" if a.dry_run else "created"
    print(f"vault {cfg.vault}: {verb} {len(created)} files, kept {len(skipped)} existing"
          + (f", {ignore_lines} .gitignore lines added" if ignore_lines else ""))
    for rel in created:
        print(f"  + {rel}")
    inside_git = subprocess.run(["git", "-C", str(cfg.vault), "rev-parse", "--is-inside-work-tree"],
                                capture_output=True, text=True).returncode == 0 if cfg.vault.exists() else False
    print(f"git: vault is {'inside a git repo' if inside_git else 'NOT in a git repo (optional: git init it)'}")
    if cfg.work_root and cfg.vault not in [cfg.work_root, *cfg.work_root.parents]:
        print("note: [work].root lies outside the vault; `find --work` cannot reach it")


# ---------------------------------------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--profile", help="path to .agent-hq/profile.toml (default: env AGENT_HQ_PROFILE, then walk up)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("find", help="search cards and vault notes")
    s.add_argument("terms", nargs="+")
    s.add_argument("--area")
    s.add_argument("--limit", type=int, default=8)
    g = s.add_mutually_exclusive_group()
    g.add_argument("--cards-only", action="store_true")
    g.add_argument("--notes-only", action="store_true")
    s.add_argument("--no-stale", action="store_true", help="skip the git comparison")
    s.add_argument("--work", action="store_true", help="also search the working-state zone ([work].root)")
    s.set_defaults(fn=cmd_find)
    s = sub.add_parser("owner", help="which cards cover these files or folders")
    s.add_argument("paths", nargs="+")
    s.add_argument("--limit", type=int, default=10)
    s.add_argument("--no-stale", action="store_true")
    s.set_defaults(fn=cmd_owner)
    s = sub.add_parser("deps", help="dependencies of a card and the cards that use it")
    s.add_argument("title", nargs="+")
    s.add_argument("--no-stale", action="store_true")
    s.set_defaults(fn=cmd_deps)
    s = sub.add_parser("stale", help="cards whose code changed since their commit")
    s.add_argument("titles", nargs="*")
    s.add_argument("--area")
    s.add_argument("--fetch", action="store_true")
    s.set_defaults(fn=cmd_stale)
    s = sub.add_parser("marked", help="cards that are not verified")
    s.set_defaults(fn=cmd_marked)
    s = sub.add_parser("mark-stale", help="set status: stale on cards a merged change touches")
    s.add_argument("--repo", required=True, help="repo key from the profile")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--pr", type=int)
    g.add_argument("--range")
    g.add_argument("--files", nargs="+")
    s.add_argument("--reason")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(fn=cmd_mark_stale)
    s = sub.add_parser("index", help="rebuild .index/atlas.json and the generated notes")
    s.set_defaults(fn=cmd_index)
    s = sub.add_parser("init", help="add [kb] to the profile if missing and scaffold the vault (idempotent)")
    s.add_argument("--vault-root", help="vault folder relative to the project root (only used when [kb] is missing)")
    s.add_argument("--atlas-dir", help=f"atlas folder inside the vault (default {DEFAULT_ATLAS_DIR!r})")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(fn=None)
    a = p.parse_args(argv)
    if a.cmd == "init":
        cmd_init(a, a.profile)
    else:
        a.fn(a, load_config(a.profile))


if __name__ == "__main__":
    main()
