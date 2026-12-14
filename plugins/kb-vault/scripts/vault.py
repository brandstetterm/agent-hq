#!/usr/bin/env python3
"""Look up notes in the knowledge base vault and set the vault up.

  vault.py [--profile P] find <terms...> [--limit N] [--work]   search the vault's Markdown notes
  vault.py ... init [--vault-root PATH] [--dry-run]              add [kb] to the profile if missing, scaffold the vault

Configuration comes from the agent-hq profile (`.agent-hq/profile.toml`): [kb].root (vault root), [kb].exclude
(more vault folders `find` skips) and [work].root (the working-state zone, skipped by `find` unless --work).
Profile discovery: --profile PATH -> env AGENT_HQ_PROFILE -> walk up from the current folder.
`find` skips the work root, `Meta/Templates/`, hidden folders (e.g. `.obsidian`, `.index`) and `[kb].exclude`.
Python >= 3.9, standard library only (TOML via tomllib, tomli or the bundled _toml.py fallback).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _toml  # noqa: E402  (tomllib, tomli or the built-in fallback parser)

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_VAULT = PLUGIN_ROOT / "templates" / "vault"
TEMPLATES_ZONE = "Meta/Templates"


# ---------------------------------------------------------------------------------------------------------------------
# Profile


@dataclass
class Config:
    profile: Path
    project_root: Path
    vault: Path
    work_root: Path | None
    exclude: list[str] = field(default_factory=list)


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


def read_profile(prof: Path) -> dict:
    try:
        return _toml.loads(prof.read_text(encoding="utf-8"))
    except _toml.TOMLDecodeError as e:
        sys.exit(f"{prof}: invalid TOML: {e}")


def load_config(profile_arg: str | None) -> Config:
    prof = find_profile(profile_arg)
    data = read_profile(prof)
    root = prof.parent.parent
    kb = data.get("kb") or {}
    if not kb.get("root"):
        sys.exit(f"{prof} has no [kb] root: run the kb-vault-init skill (`vault.py init --vault-root PATH`)")
    work = (data.get("work") or {}).get("root")
    return Config(prof, root, (root / kb["root"]).resolve(), (root / work).resolve() if work else None,
                  [str(e) for e in (kb.get("exclude") or [])])


def toml_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)  # JSON string escapes are valid TOML basic-string escapes


def meta(text: str) -> dict[str, str]:
    """Flat scalar fields of a note's frontmatter (enough for the find listing)."""
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    out = {}
    for line in text[3:end if end > 0 else 0].splitlines():
        m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*?)\s*$", line)
        if m and m.group(2) and m.group(2)[0] not in "[{":
            v = re.split(r"\s+#", m.group(2), maxsplit=1)[0].strip()
            out[m.group(1)] = v[1:-1] if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"" else v
    return out


# ---------------------------------------------------------------------------------------------------------------------
# find


def excluded_prefixes(cfg: Config, work: bool) -> list[str]:
    out = [TEMPLATES_ZONE + "/", *[e.strip("/") + "/" for e in cfg.exclude]]
    if cfg.work_root and not work:
        try:
            out.append(cfg.work_root.relative_to(cfg.vault).as_posix() + "/")
        except ValueError:
            pass  # work root lies outside the vault: nothing to skip
    return out


def search(cfg: Config, terms: list[str], work: bool) -> list[tuple[int, str, dict, str]]:
    toks = [t for w in terms for t in re.split(r"\s+", w.lower()) if t]
    skip = tuple(excluded_prefixes(cfg, work))
    notes = []
    for p in cfg.vault.rglob("*.md"):
        rel = p.relative_to(cfg.vault).as_posix()
        if any(x.startswith(".") for x in Path(rel).parts) or rel.startswith(skip):
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        low, name = text.lower(), p.stem.lower()
        score = sum(5 * (t in name) + min(low.count(t), 5) for t in toks)
        if score and all(t in low or t in name for t in toks):
            fm = meta(text)
            shown = {k: fm[k] for k in ("type", "status", "verified", "updated", "version") if fm.get(k)}
            line = next((ln.strip() for ln in text.splitlines() if any(t in ln.lower() for t in toks)
                         and not ln.startswith(("---", "tags", "  -"))), "")
            notes.append((score, rel, shown, line))
    notes.sort(key=lambda x: (-x[0], x[1]))
    return notes


def cmd_find(a, cfg: Config) -> None:
    if not cfg.vault.is_dir():
        sys.exit(f"vault folder missing: {cfg.vault} (run `vault.py init`)")
    notes = search(cfg, a.terms, a.work)
    print(f"## Vault notes ({len(notes)} match, showing {min(a.limit, len(notes))})")
    for _, rel, shown, line in notes[: a.limit]:
        print(f"- {rel}  [{', '.join(f'{k} {v}' for k, v in shown.items())}]")
        if line:
            print(f"    {line[:200]}")


# ---------------------------------------------------------------------------------------------------------------------
# init (profile [kb] + vault skeleton)


def merge_gitignore(src: Path, dest: Path, dry: bool) -> int:
    have = set(dest.read_text(encoding="utf-8").splitlines())
    add = [ln for ln in src.read_text(encoding="utf-8").splitlines() if ln.strip() and ln not in have]
    if add and not dry:
        text = dest.read_text(encoding="utf-8")
        dest.write_text(text + ("" if text.endswith("\n") or not text else "\n")
                        + "\n# added by kb-vault\n" + "\n".join(add) + "\n", encoding="utf-8")
    return len(add)


def scaffold(vault: Path, dry: bool) -> tuple[list[str], list[str], int]:
    created, skipped, ignore_lines = [], [], 0
    for src in sorted(TEMPLATE_VAULT.rglob("*")):
        if not src.is_file() or src.name == ".DS_Store":
            continue
        rel = src.relative_to(TEMPLATE_VAULT).as_posix()
        dest = vault / rel
        if rel == ".gitignore" and dest.exists():
            ignore_lines = merge_gitignore(src, dest, dry)
            continue
        if dest.exists():
            skipped.append(rel)
            continue
        created.append(rel)
        if not dry:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
    return created, skipped, ignore_lines


def cmd_init(a, profile_arg: str | None) -> None:
    prof = find_profile(profile_arg)
    kb = read_profile(prof).get("kb")
    if kb is None:
        if not a.vault_root:
            sys.exit(f"{prof} has no [kb] table: pass --vault-root PATH (relative to the project root)")
        block = f"\n[kb]                             # kb-vault plugin\nroot = {toml_str(a.vault_root)}\n"
        if not a.dry_run:
            text = prof.read_text(encoding="utf-8")
            prof.write_text(text + ("" if text.endswith("\n") else "\n") + block, encoding="utf-8")
        print(f"profile: {'would add' if a.dry_run else 'added'} [kb] root = {a.vault_root!r}")
        if a.dry_run:
            print("(dry run: vault not scaffolded)")
            return
    elif not kb.get("root"):
        # the core profile template ships `[kb]` with commented-out keys: fill in `root` under the header
        if not a.vault_root:
            sys.exit(f"{prof} has a [kb] table without `root`: pass --vault-root PATH (relative to the project root)")
        lines = prof.read_text(encoding="utf-8").splitlines(keepends=True)
        at = next((i for i, ln in enumerate(lines) if re.match(r"^\s*\[kb\]\s*(#.*)?$", ln)), None)
        if at is None:
            sys.exit(f"{prof}: [kb] is not a plain `[kb]` table; add `root = {toml_str(a.vault_root)}` to it by hand")
        if not a.dry_run:
            lines.insert(at + 1, f"root = {toml_str(a.vault_root)}                    # kb-vault plugin\n")
            prof.write_text("".join(lines), encoding="utf-8")
        print(f"profile: {'would add' if a.dry_run else 'added'} [kb] root = {a.vault_root!r}")
        if a.dry_run:
            print("(dry run: vault not scaffolded)")
            return
    else:
        print(f"profile: [kb] already present (root = {kb['root']!r}), unchanged")
        if a.vault_root and Path(a.vault_root) != Path(kb["root"]):
            print(f"  note: --vault-root {a.vault_root!r} ignored, the profile wins")
    cfg = load_config(str(prof))
    created, skipped, ignore_lines = scaffold(cfg.vault, a.dry_run)
    verb = "would create" if a.dry_run else "created"
    print(f"vault {cfg.vault}: {verb} {len(created)} files, kept {len(skipped)} existing"
          + (f", {ignore_lines} .gitignore lines added" if ignore_lines else ""))
    for rel in created:
        print(f"  + {rel}")
    inside_git = cfg.vault.exists() and subprocess.run(
        ["git", "-C", str(cfg.vault), "rev-parse", "--is-inside-work-tree"], capture_output=True, text=True
    ).returncode == 0
    print(f"git: vault is {'inside a git repo' if inside_git else 'NOT in a git repo (optional: git init it)'}")
    if cfg.work_root and cfg.vault not in [cfg.work_root, *cfg.work_root.parents]:
        print("note: [work].root lies outside the vault; `find --work` cannot reach it")


# ---------------------------------------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--profile", help="path to .agent-hq/profile.toml (default: env AGENT_HQ_PROFILE, then walk up)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("find", help="search the vault's notes")
    s.add_argument("terms", nargs="+")
    s.add_argument("--limit", type=int, default=8)
    s.add_argument("--work", action="store_true", help="also search the working-state zone ([work].root)")
    s = sub.add_parser("init", help="add [kb] to the profile if missing and scaffold the vault (idempotent)")
    s.add_argument("--vault-root", help="vault folder relative to the project root (only used when [kb] is missing)")
    s.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)
    if a.cmd == "init":
        cmd_init(a, a.profile)
    else:
        cmd_find(a, load_config(a.profile))


if __name__ == "__main__":
    main()
