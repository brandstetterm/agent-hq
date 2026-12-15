#!/usr/bin/env python3
"""Prints the state of the build loop for the panel: finds the agent-hq core plugin and runs its `loop.py export`.

Core is looked up in AGENT_HQ_PLUGIN_DIRS, beside this plugin (a clone of the marketplace), then among the installed
plugins of this project. Python >= 3.9, standard library only. Reads only.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Iterator, Optional

LOOP = Path("scripts") / "loop.py"


def installed(project: Path, config: Path) -> list[Path]:
    """Install folders of agent-hq that count for this project: its own installs (deepest first), then user-wide ones."""
    try:
        plugins = json.loads((config / "plugins/installed_plugins.json").read_text(encoding="utf-8"))["plugins"]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    hits = []
    for key, entries in plugins.items():
        for e in entries if key.split("@", 1)[0] == "agent-hq" else []:
            where = Path(e["projectPath"]).resolve() if e.get("projectPath") else None
            if e.get("installPath") and (where is None or where == project or where in project.parents):
                hits.append((len(where.parts) if where else 0, e.get("lastUpdated") or "", Path(e["installPath"])))
    return [path for _, _, path in sorted(hits, key=lambda h: h[:2], reverse=True)]


def candidates(project: Path, config: Path) -> Iterator[Path]:
    for d in filter(None, os.environ.get("AGENT_HQ_PLUGIN_DIRS", "").split(os.pathsep)):
        yield from (Path(d).expanduser(), Path(d).expanduser() / "agent-hq")
    yield Path(__file__).resolve().parents[2] / "agent-hq"
    yield from installed(project, config)


def find_loop(project: Path, config: Optional[Path] = None) -> Optional[Path]:
    config = config or Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    return next((c / LOOP for c in candidates(project, config) if (c / LOOP).is_file()), None)


def main() -> int:
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).resolve()
    loop = find_loop(project)
    if loop is None:
        print("agent-hq 0.4 or newer is not installed for this project", file=sys.stderr)
        return 1
    os.chdir(project)
    sys.stdout.flush()
    os.execv(sys.executable, [sys.executable, str(loop), "export"])


if __name__ == "__main__":
    sys.exit(main())
