#!/usr/bin/env python3
"""CI check: every `${CLAUDE_PLUGIN_ROOT}/...` path referenced in Markdown or JSON exists. Python >= 3.9 stdlib.

Only files inside `plugins/<name>/` are checked, each against its own plugin folder: that is where Claude Code
substitutes the variable. Docs outside the plugins may show it for example plugins that do not exist.
Placeholders end the path at the first character that cannot be part of a file name (`<`, `…`, `*`, backtick,
quote), so `${CLAUDE_PLUGIN_ROOT}/templates/topic/<name>.md` checks the
existing folder `templates/topic/`.

Usage: python3 scripts/ci_check_refs.py [repo-root]   (exit 1 and one line per broken reference)
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REF = re.compile(r"\$\{CLAUDE_PLUGIN_ROOT\}/([A-Za-z0-9_./-]*)")
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv"}


def candidates(path: str) -> list:
    """The referenced path and, if it ends like a sentence ("see hq.py."), the path without the final dot."""
    out = [path]
    if path.endswith(".") and not path.endswith("/."):
        out.append(path.rstrip("."))
    return out


def plugin_dir(f: Path, root: Path) -> Path | None:
    rel = f.relative_to(root).parts
    if len(rel) >= 2 and rel[0] == "plugins":
        return root / "plugins" / rel[1]
    return None


def check(root: Path) -> list:
    errors = []
    for f in sorted((root / "plugins").rglob("*")):
        if f.suffix not in (".md", ".json") or not f.is_file():
            continue
        if any(part in SKIP_DIRS for part in f.relative_to(root).parts):
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        home = plugin_dir(f, root)
        if home is None:
            continue
        for n, line in enumerate(text.splitlines(), 1):
            for m in REF.finditer(line):
                ref = m.group(1)
                if not ref.strip("./"):
                    continue
                if not any((home / c).exists() for c in candidates(ref)):
                    errors.append(f"{f.relative_to(root)}:{n}: ${{CLAUDE_PLUGIN_ROOT}}/{ref} not found in "
                                  f"{home.relative_to(root)}")
    return errors


def main(argv: list) -> int:
    root = Path(argv[1] if len(argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
    errors = check(root)
    for e in errors:
        print(e)
    print(f"ci_check_refs: {len(errors)} broken reference(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
