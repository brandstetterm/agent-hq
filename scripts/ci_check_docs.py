#!/usr/bin/env python3
"""CI check: the docs match the code. Python >= 3.9 stdlib.

- every key of the profile schema (profile.py) is in its section of docs/reference/profile.md and in the template
- README "Status" and the newest CHANGELOG entry name the version of the core plugin
- every relative link and image in README, CONTRIBUTING and docs/ resolves, including its #anchor

Usage: python3 scripts/ci_check_docs.py [repo-root]   (exit 1 and one line per problem)
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

LINK = re.compile(r"\]\(([^)\s]+)\)")


def sections(text: str) -> dict:
    """Profile table name → text of its `## ` section (`[[repos]]` and `[repos]` alike)."""
    out = {}
    for part in re.split(r"(?m)^## ", text)[1:]:
        m = re.match(r"`\[+([a-z_]+)\]+`", part)
        if m:
            out[m[1]] = part
    return out


def profile_keys(root: Path) -> dict:
    sys.path.insert(0, str(root / "plugins/agent-hq/scripts"))
    import profile as P  # the plugin's module, not the standard library's
    keys = {sec: list(v) for sec, v in P.DEFAULTS.items() if isinstance(v, dict)}
    return {**keys, "repos": ["key", "path", *P.REPO_DEFAULTS], "gates": list(P.GATE_DEFAULTS), "review_bots": list(P.BOT_DEFAULTS)}


def anchors(text: str) -> set:
    """GitHub's heading anchors."""
    out: dict = {}
    body = re.sub(r"(?ms)^```.*?^```", "", text)
    for h in re.findall(r"(?m)^#+ (.+)$", body):
        h = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", h).strip().lower()
        a = re.sub(r"[^\w\- ]", "", h).replace(" ", "-")
        n = out.get(a, 0)
        out[a] = n + 1
        if n:
            out[f"{a}-{n}"] = 1
    return set(out)


def check(root: Path) -> list:
    errors = []
    reference = sections((root / "docs/reference/profile.md").read_text(encoding="utf-8"))
    template = (root / "plugins/agent-hq/templates/profile.toml").read_text(encoding="utf-8")
    legacy = {("review", "extra_gates")}
    for sec, keys in profile_keys(root).items():
        for k in keys:
            if f"`{k}`" not in reference.get(sec, ""):
                errors.append(f"docs/reference/profile.md: [{sec}] {k} is not documented")
            if (sec, k) not in legacy and not re.search(rf"(?m)^(?:# ?)?{k} = ", template):
                errors.append(f"templates/profile.toml: [{sec}] {k} is missing")
    version = json.loads((root / "plugins/agent-hq/.claude-plugin/plugin.json").read_text(encoding="utf-8"))["version"]
    readme = (root / "README.md").read_text(encoding="utf-8")
    if f"`{version}`" not in readme.split("## Status", 1)[-1]:
        errors.append(f"README.md: section Status does not name version {version}")
    newest = re.search(r"(?m)^## (\S+)", (root / "CHANGELOG.md").read_text(encoding="utf-8"))
    if not newest or newest[1] != version:
        errors.append(f"CHANGELOG.md: the newest entry is {newest and newest[1]}, the core plugin is {version}")
    for f in [root / "README.md", root / "CONTRIBUTING.md", root / "CHANGELOG.md", *sorted((root / "docs").rglob("*.md"))]:
        text = f.read_text(encoding="utf-8")
        for link in LINK.findall(re.sub(r"(?ms)^```.*?^```|`[^`\n]*`(?!\])", "", text)):
            if re.match(r"[a-z]+:", link):
                continue
            path, _, anchor = link.partition("#")
            target = (f.parent / path).resolve() if path else f
            if not target.exists():
                errors.append(f"{f.relative_to(root)}: link {link} leads nowhere")
            elif anchor and target.suffix == ".md" and anchor not in anchors(target.read_text(encoding="utf-8")):
                errors.append(f"{f.relative_to(root)}: link {link}: no such heading")
    return errors


def main(argv: list) -> int:
    errors = check(Path(argv[1] if len(argv) > 1 else Path(__file__).resolve().parent.parent).resolve())
    for e in errors:
        print(e)
    print(f"ci_check_docs: {len(errors)} problem(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
