#!/usr/bin/env python3
"""agent-hq in other harnesses: writes its skills, roles and hooks in the format of OpenCode and Codex.
Python >= 3.9, standard library only. Used through `hq.py harness install | check | remove`.

Source of truth are the plugin folders; what this module writes into a project is generated, local to the machine (it
holds absolute paths) and kept out of git through .git/info/exclude. A file that agent-hq did not write is never
touched: the list of written files with their hashes is in .agent-hq/.state/harness.json.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

CORE = Path(__file__).resolve().parent.parent          # plugins/agent-hq
PLUGINS = CORE.parent
TIERS = {"opus": "strong", "sonnet": "standard", "haiku": "light"}  # model of a role file -> what it needs
NAMES = re.compile(r"(?<![\w/.-])/?(agent-hq|kb-vault|feature-atlas|stack-[a-z]+):([a-z][a-z-]*)")
SHARED = ".agents/skills"                              # read by OpenCode and Codex
MANIFEST = "harness.json"


class HarnessError(Exception):
    pass


# ---------------------------------------------------------------- reading the plugins

def split(text: str) -> tuple[dict[str, str], str]:
    """(frontmatter, body) of a skill or role file; its values are plain one-line strings."""
    m = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
    if not m:
        raise HarnessError("no frontmatter")
    return dict(line.split(": ", 1) for line in m[1].splitlines() if ": " in line), m[2]


def translate(text: str, plugin: Path) -> str:
    return NAMES.sub(r"\1-\2", text.replace("${CLAUDE_PLUGIN_ROOT}", str(plugin)))


def plugins_of(prof: Any) -> list[Path]:
    names = ["agent-hq"]
    for r in prof.repos:
        names += [s.split(":")[0] for s in prof.stack_skills(r) if ":" in s]
    if prof.data["kb"]["root"]:
        names.append("kb-vault")
    if prof.data["kb"]["atlas_dir"]:
        names.append("feature-atlas")
    missing = [n for n in dict.fromkeys(names) if n.startswith(("agent-hq", "kb-", "feature-", "stack-")) and not (PLUGINS / n / "skills").is_dir()]
    if missing:
        raise HarnessError(f"{', '.join(missing)} not found next to {CORE}: run hq.py from a clone of the agent-hq repository")
    return [PLUGINS / n for n in dict.fromkeys(names) if (PLUGINS / n / "skills").is_dir()]


# ---------------------------------------------------------------- writing

def quoted(v: str) -> str:
    """A double-quoted string that YAML and TOML both read."""
    return json.dumps(v, ensure_ascii=False)


def skills(prof: Any, harnesses: list[str]) -> dict[str, str]:
    out = {}
    for plugin in plugins_of(prof):
        for src in sorted((plugin / "skills").glob("*/SKILL.md")):
            meta, body = split(src.read_text(encoding="utf-8"))
            name = f"{plugin.name}-{src.parent.name}"
            head = (f"---\nname: {name}\ndescription: {quoted(translate(meta['description'], plugin))}\n---\n"
                    f"First read `{CORE}/process/harness.md`: how your harness does what this text asks for. "
                    "`$ARGUMENTS` stands for what the owner wrote after the name of the skill.\n")
            for f in sorted(src.parent.rglob("*")):
                if not f.is_file() or "__pycache__" in f.parts or f.name.startswith("."):
                    continue
                text = f.read_text(encoding="utf-8")
                out[f"{SHARED}/{name}/{f.relative_to(src.parent).as_posix()}"] = (
                    head + translate(body, plugin) if f == src else translate(text, plugin) if f.suffix == ".md" else text)
    if "codex" in harnesses:  # OpenCode reads .claude/skills itself
        for src in sorted((prof.project_root / ".claude" / "skills").glob("stack-*/SKILL.md")):
            out[f"{SHARED}/{src.parent.name}/SKILL.md"] = src.read_text(encoding="utf-8")
    return out


def roles() -> list[tuple[dict[str, str], str]]:
    return [split(p.read_text(encoding="utf-8")) for p in sorted((CORE / "agents").glob("*.md"))]


def model_for(prof: Any, harness: str, meta: dict[str, str]) -> str:
    """The profile's model for a role: by its name, else by what it needs. "" = the model of the session."""
    models = prof.data["harness"].get(harness, {})
    return models.get(meta["name"]) or models.get(TIERS.get(meta.get("model", ""), ""), "")


def guards(prof: Any) -> list[str]:
    """The guard scripts that apply: the core and the installed stack packs."""
    return [str(CORE / "hooks" / "guard.py")] + [str(g) for p in plugins_of(prof) if p != CORE for g in sorted((p / "hooks").glob("guard_*.py"))]


def opencode(prof: Any) -> dict[str, str]:
    out = {".opencode/plugins/agent-hq.js": (CORE / "harness" / "opencode.js").read_text(encoding="utf-8")
           .replace('"__ROOT__"', json.dumps(str(CORE))).replace('["__GUARDS__"]', json.dumps(guards(prof)))}
    for meta, body in roles():
        model = model_for(prof, "opencode", meta)
        head = [f"description: {quoted(translate(meta['description'], CORE))}", "mode: subagent"]
        head += [f"model: {quoted(model)}"] if model else []
        head += ["permission:", "  edit: deny"] if "Write" in meta.get("disallowedTools", "") else []
        out[f".opencode/agents/agent-hq-{meta['name']}.md"] = "---\n" + "\n".join(head) + "\n---\n" + translate(body, CORE)
    return out


def codex(prof: Any) -> dict[str, str]:
    def hook(script: str, *args: str) -> dict:
        return {"type": "command", "command": " ".join(["python3", quoted(script), *args]), "timeout": 15}

    out = {".codex/hooks.json": json.dumps({"hooks": {
        "PreToolUse": [{"matcher": "Bash", "hooks": [hook(g, "--harness", "codex") for g in guards(prof)]}],
        "Stop": [{"hooks": [hook(str(CORE / "hooks" / "loop_stop.py"))]}]}}, indent=2) + "\n"}
    for meta, body in roles():
        model = model_for(prof, "codex", meta)
        lines = [f"name = {quoted('agent-hq-' + meta['name'])}", f"description = {quoted(translate(meta['description'], CORE))}"]
        lines += [f"model = {quoted(model)}"] if model else []
        lines += [f"model_reasoning_effort = {quoted(meta['effort'])}"] if meta.get("effort") else []
        read_only = "You have no permission to change files: report, do not edit.\n\n" if "Write" in meta.get("disallowedTools", "") else ""
        lines.append(f"developer_instructions = {quoted(read_only + translate(body, CORE).strip())}")
        out[f".codex/agents/agent-hq-{meta['name']}.toml"] = "\n".join(lines) + "\n"
    return out


WRITERS = {"opencode": opencode, "codex": codex}


def files(prof: Any, harnesses: list[str]) -> dict[str, str]:
    out = skills(prof, harnesses) if harnesses else {}
    for h in harnesses:
        out.update(WRITERS[h](prof))
    return out


# ---------------------------------------------------------------- install, check, remove

def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def manifest(prof: Any) -> dict:
    try:
        return json.loads((prof.state_dir / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"harnesses": [], "files": {}}


def read(path: Path) -> Any:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def plan(prof: Any, harnesses: list[str]) -> dict[str, list[str]]:
    """What an install of exactly these harnesses would do: write, remove, keep (foreign or edited by hand)."""
    old, new = manifest(prof)["files"], files(prof, harnesses)
    todo: dict[str, list[str]] = {"write": [], "remove": [], "keep": []}
    for rel in sorted({*old, *new}):
        path = prof.project_root / rel
        is_there = path.exists() or path.is_symlink()
        now = read(path) if is_there else None
        if rel in new and now == new[rel]:
            continue
        if is_there and (now is None or old.get(rel) != digest(now)):
            todo["keep"].append(rel)
        elif rel in new:
            todo["write"].append(rel)
        elif is_there:
            todo["remove"].append(rel)
    return todo


def apply(prof: Any, harnesses: list[str]) -> dict[str, list[str]]:
    todo, new, old = plan(prof, harnesses), files(prof, harnesses), manifest(prof)["files"]
    for rel in todo["write"]:
        path = prof.project_root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(new[rel], encoding="utf-8")
    for rel in todo["remove"]:
        path = prof.project_root / rel
        path.unlink()
        for parent in path.parents:
            if parent == prof.project_root or any(parent.iterdir()):
                break
            parent.rmdir()
    # an edited file of ours stays on the list, so `check` goes on naming it
    ours = {rel: digest(text) for rel, text in new.items() if rel not in todo["keep"]}
    ours.update({rel: old[rel] for rel in todo["keep"] if rel in old})
    path = prof.state_path(MANIFEST)
    if ours:
        path.write_text(json.dumps({"harnesses": harnesses, "files": ours}, indent=1) + "\n", encoding="utf-8")
    elif path.exists():
        path.unlink()
    exclude(prof.project_root, sorted(ours))
    return todo


def exclude(root: Path, paths: list[str]) -> None:
    """Keep the generated files out of git, if the project folder is in a repository. Local, not in .gitignore."""
    import gates
    try:
        top = gates.toplevel(root)
        file = Path(gates.git(root, "rev-parse", "--git-path", "info/exclude"))
    except gates.GateError:
        return
    file = file if file.is_absolute() else root / file
    start, end = "# agent-hq harness files", "# end agent-hq"
    text = re.sub(rf"{start}\n.*?{end}\n", "", read(file) or "", flags=re.S)
    sub = root.resolve().relative_to(top.resolve()).as_posix()
    prefix = "/" if sub == "." else f"/{sub}/"
    folders = {"/".join(p.split("/")[:3]) + "/" if p.startswith(SHARED) else p for p in paths}
    if folders:
        text += ("" if not text or text.endswith("\n") else "\n") + "\n".join([start, *(prefix + f for f in sorted(folders)), end]) + "\n"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
