#!/usr/bin/env python3
"""profile.py — loader for the agent-hq project profile (`.agent-hq/profile.toml`).

Discovery (CONVENTIONS §3): explicit path (`--profile`) → env `AGENT_HQ_PROFILE` → walk up from the
start folder (default: cwd) looking for `.agent-hq/profile.toml`. Relative paths inside the profile are
relative to the project root, i.e. the folder that contains `.agent-hq/`.

Schema and defaults: CONVENTIONS §4. Required keys: project.name, project.owner, work.root.

Stdlib only and Python ≥ 3.9: TOML is read with tomllib (3.11+), else tomli, else the bundled `_toml.py`.

Import it by file path (the module name `profile` shadows a stdlib module):
    spec = importlib.util.spec_from_file_location("agent_hq_profile", path_to_this_file)
"""
from __future__ import annotations

import copy
import importlib.util
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Optional


def _toml_loader():
    """tomllib (Python ≥ 3.11) → tomli → the bundled `_toml.py` subset parser (Python 3.9/3.10)."""
    try:
        import tomllib  # type: ignore[import-not-found]
        return tomllib.loads, "tomllib"
    except ModuleNotFoundError:
        pass
    try:
        import tomli  # type: ignore[import-not-found]
        return tomli.loads, "tomli"
    except ModuleNotFoundError:
        pass
    spec = importlib.util.spec_from_file_location("agent_hq_toml", Path(__file__).resolve().parent / "_toml.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod.loads, "_toml"


toml_loads, TOML_BACKEND = _toml_loader()

PROFILE_DIR = ".agent-hq"
PROFILE_FILE = "profile.toml"
ENV_PROFILE = "AGENT_HQ_PROFILE"
TEAMS = ("build", "office")
STACK_OTHER = "other"
# built-in stack packs of this marketplace: stack name -> skill name (CONVENTIONS §7)
BUILTIN_STACK_SKILLS = {
    "typescript": "stack-typescript:typescript",
    "react": "stack-react:react",
    "nextjs": "stack-nextjs:nextjs",
    "python": "stack-python:python",
}
# layering: a stack implies its base stacks, which load first (nextjs -> react -> typescript)
STACK_IMPLIES = {"react": ("typescript",), "nextjs": ("react",)}
# stack names of 0.2, gone since 0.5.0: no skill, `hq.py doctor` names the replacement
RETIRED_STACKS = {"nextjs-pnpm": "nextjs", "python-uv": "python"}
STACK_NAME_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
SKILL_NAME_RE = re.compile(r"[A-Za-z0-9][\w.-]*(?::[A-Za-z0-9][\w.-]*)?")

DEFAULTS: dict[str, Any] = {
    "project": {"name": None, "context": "", "owner": None, "chat_language": "en", "pr_language": "en"},
    "work": {"root": None, "git": True, "commit_paths_only": True},
    "ids": {"build": "B", "office": "O"},
    "github": {"org": ""},
    "repos": [],
    "worktree": {"dir": ".worktrees", "copy_files": []},
    "devserver": {"protected_ports": [], "env": {}},
    "ui_check": {"enabled": False, "design_source": "none"},
    "review": {"max_rounds": 3, "contract_pairs": [], "pre_pr_round": False, "extra_gates": []},
    "guardrails": {
        "read_max_lines": 400,
        "read_only_roles": ["researcher", "reviewer", "expert", "pr-reviewer", "governance-analyst", "Explore"],
    },
    "limits": {"max_parallel_agents": 4, "context_restart_pct": 60},
    "external_effects": {
        "ask": ["gh pr comment", "gh pr review", "gh issue create", "gh issue comment",
                "gh api -X POST", "gh api --method POST"],
        "standing_approvals": [],
        "api_allow": [],
    },
    "models": {},
    "harness": {},
    "kb": {"root": "", "atlas_dir": ""},
    "gates": [],
    "loop": {"enforce": "block"},
    "review_bots": [],
}
GATE_DEFAULTS: dict[str, Any] = {"name": "", "run": "", "repo": "", "files": [], "when": "wp", "mode": "block",
                                 "on_fail": "", "timeout": 900}
GATE_CHOICES = {"when": ("wp", "handoff"), "mode": ("block", "report")}
BOT_DEFAULTS: dict[str, Any] = {"name": "", "login": "", "ignore": ""}
ENFORCE = ("off", "warn", "block")
REPO_DEFAULTS: dict[str, Any] = {"github": "", "base": "main", "stack": "other", "stack_skill": "",
                                  "rules": [], "docs": []}
HARNESS_TIERS = ("strong", "standard", "light")   # what a role needs; [harness.<name>] says which model that is
HARNESSES = ("opencode", "codex")                 # besides Claude Code, which loads the plugins itself
REQUIRED = (("project", "name"), ("project", "owner"), ("work", "root"))

# Process-internal wording that must never reach a product repo (diffs, commit messages); topic IDs are added
# from [ids]. Work-package numbers, decision / review IDs, ledger references and review-round wording.
LEAK_WORDING = (
    r"\bWP-?\d{2}\b",
    r"\b[DR]-\d{3}\b",
    r"\b[Ll]edger #",
    r"\b[Dd]esign [Rr]ev \d",
    r"\b[Rr]eview[- ]round\b",
    r"\b[Dd]ecision[- ]round\b",
)


class ProfileError(Exception):
    """The profile is missing, unreadable or invalid."""


def _merge(base: Any, over: Any) -> Any:
    if isinstance(base, dict) and isinstance(over, dict):
        out = dict(base)
        for k, v in over.items():
            out[k] = _merge(base[k], v) if k in base else v
        return out
    return over


def find_profile(explicit: Optional[str] = None, start: Optional[str] = None) -> Optional[Path]:
    """Path of the profile per CONVENTIONS §3, or None. An explicit/env path that does not exist is an error."""
    for given, label in ((explicit, "--profile"), (os.environ.get(ENV_PROFILE), ENV_PROFILE)):
        if given:
            p = Path(given).expanduser()
            if not p.is_file():
                raise ProfileError(f"{label} points to {p}, which is not a file")
            return p.resolve()
    here = Path(start or os.getcwd()).resolve()
    for d in (here, *here.parents):
        cand = d / PROFILE_DIR / PROFILE_FILE
        if cand.is_file():
            return cand
    return None


class Profile:
    """Resolved profile: `data` holds every key of CONVENTIONS §4 with defaults filled in."""

    def __init__(self, data: dict[str, Any], path: Optional[Path], project_root: Path):
        self.data = data
        self.path = path
        self.project_root = project_root

    # ------------------------------------------------------------ construction

    @classmethod
    def from_dict(cls, raw: dict[str, Any], project_root: Path, path: Optional[Path] = None) -> "Profile":
        data = _merge(copy.deepcopy(DEFAULTS), raw)
        _validate(data)
        data["repos"] = [_merge(copy.deepcopy(REPO_DEFAULTS), r) for r in data["repos"]]
        data["gates"] = [_merge(copy.deepcopy(GATE_DEFAULTS), g) for g in data["gates"]]
        data["review_bots"] = [_merge(copy.deepcopy(BOT_DEFAULTS), b) for b in data["review_bots"]]
        return cls(data, path, project_root.resolve())

    @classmethod
    def load(cls, path: Path) -> "Profile":
        path = Path(path).resolve()
        try:
            raw = toml_loads(path.read_text(encoding="utf-8"))
        except OSError as e:
            raise ProfileError(f"cannot read {path}: {e}") from e
        except ValueError as e:  # tomllib/tomli/_toml decode errors are ValueErrors
            raise ProfileError(f"{path}: invalid TOML: {e}") from e
        # project root = folder containing `.agent-hq/`; a profile elsewhere (env/--profile) uses its own folder
        root = path.parent.parent if path.parent.name == PROFILE_DIR else path.parent
        try:
            return cls.from_dict(raw, root, path)
        except ProfileError as e:
            raise ProfileError(f"{path}: {e}") from e

    @classmethod
    def discover(cls, explicit: Optional[str] = None, start: Optional[str] = None) -> Optional["Profile"]:
        p = find_profile(explicit, start)
        return cls.load(p) if p else None

    @classmethod
    def for_checkout(cls, path: Path, explicit: Optional[str] = None) -> Optional["Profile"]:
        """The profile that governs the checkout `path` lies in. A linked worktree may carry its own copy of a
        tracked `.agent-hq/`; for a worktree the team created (below `worktree.dir`), or one without a profile above
        it, the profile next to the main checkout counts. So all worktrees share one state and one set of gates."""
        own = cls.discover(explicit, str(path))
        main = main_checkout(Path(path))
        if explicit or os.environ.get(ENV_PROFILE) or main is None:
            return own
        shared = cls.discover(None, str(main))
        if shared is None:
            return own
        trees = shared.resolve_path(shared.data["worktree"]["dir"])
        return shared if own is None or trees in Path(path).resolve().parents else own

    @classmethod
    def defaults(cls, work_root: Path) -> "Profile":
        """Profile used when only `--root` is given and no profile exists (built-in defaults)."""
        root = Path(work_root).resolve()
        return cls.from_dict({"project": {"name": "unnamed", "owner": "the owner"}, "work": {"root": str(root)}},
                             root)

    # ------------------------------------------------------------ accessors

    def get(self, section: str, key: str) -> Any:
        return self.data[section][key]

    @property
    def name(self) -> str:
        return self.data["project"]["name"]

    @property
    def owner(self) -> str:
        return self.data["project"]["owner"]

    @property
    def work_root(self) -> Path:
        return self.resolve_path(self.data["work"]["root"])

    @property
    def work_git(self) -> bool:
        return bool(self.data["work"]["git"])

    @property
    def org(self) -> str:
        return self.data["github"]["org"]

    @property
    def repos(self) -> list[dict[str, Any]]:
        return self.data["repos"]

    @property
    def enforce(self) -> str:
        """How hard the loop holds: `block`, `warn` or `off` (push gate, stop hook, gate steps)."""
        return self.data["loop"]["enforce"]

    @property
    def state_dir(self) -> Path:
        """Runtime state of gates.py, loop.py and pr_watch.py: local to the machine, never committed."""
        return self.project_root / PROFILE_DIR / ".state"

    def state_path(self, *parts: str) -> Path:
        """A path below `state_dir`; creates its folder and the .gitignore that keeps the state out of git."""
        p = self.state_dir.joinpath(*parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        ignore = self.state_dir / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n", encoding="utf-8")
        return p

    def checkout_repos(self, path: Path) -> list[tuple[dict[str, Any], str]]:
        """(repo entry, subfolder) of every [[repos]] entry in the same git repository as `path`, also when `path`
        is a linked worktree. Empty outside the configured repos."""
        common = git_common_dir(Path(path))
        if common is None:
            return []
        out = []
        for r in self.repos:
            where = self.resolve_path(r["path"])
            if git_common_dir(where) == common:
                out.append((r, self.git_location(r)[1] or ""))
        return out

    @property
    def read_max_lines(self) -> int:
        return int(self.data["guardrails"]["read_max_lines"])

    @property
    def read_only_roles(self) -> list[str]:
        return list(self.data["guardrails"]["read_only_roles"])

    @property
    def external_effects(self) -> list[str]:
        return list(self.data["external_effects"]["ask"])

    def resolve_path(self, p: str) -> Path:
        q = Path(p).expanduser()
        return (q if q.is_absolute() else self.project_root / q).resolve()

    def repo(self, key: str) -> Optional[dict[str, Any]]:
        for r in self.repos:
            if r["key"] == key:
                return r
        lowered = [r for r in self.repos if r["key"].lower() == key.lower()]
        return lowered[0] if len(lowered) == 1 else None

    def repo_path(self, key: str) -> Optional[Path]:
        r = self.repo(key)
        return self.resolve_path(r["path"]) if r else None

    def repo_for_path(self, path: Path) -> Optional[dict[str, Any]]:
        """The configured repo that contains `path` (deepest match), or None."""
        path = Path(path).resolve()
        best, depth = None, -1
        for r in self.repos:
            rp = self.resolve_path(r["path"])
            if (path == rp or rp in path.parents) and len(rp.parts) > depth:
                best, depth = r, len(rp.parts)
        return best

    def stack_skills(self, key_or_repo: Any) -> list[str]:
        """Resolved stack skills of a repo (key or repo dict), base first; empty for `other`."""
        r = self.repo(key_or_repo) if isinstance(key_or_repo, str) else key_or_repo
        if r is None:
            raise ProfileError(f"unknown repo '{key_or_repo}'")
        return resolve_stack_skills(r)["skills"]

    def stack_skill(self, key_or_repo: Any) -> Optional[str]:
        """Top (last) resolved stack skill of a repo, None for `other`. Kept for 0.2 callers; use stack_skills."""
        skills = self.stack_skills(key_or_repo)
        return skills[-1] if skills else None

    def id_prefix(self, team: str) -> str:
        if team not in TEAMS:
            raise ProfileError(f"unknown team '{team}' (one of: {', '.join(TEAMS)})")
        return self.data["ids"][team]

    def id_prefixes(self) -> dict[str, str]:
        return {t: self.data["ids"][t] for t in TEAMS}

    def id_pattern(self, team: Optional[str] = None) -> str:
        """Regex source for topic IDs (`B-014`) of one team or of all teams."""
        prefixes = [self.id_prefix(team)] if team else list(self.id_prefixes().values())
        return r"(?:" + "|".join(re.escape(p) for p in prefixes) + r")-\d{3,}"

    def leak_regex(self) -> re.Pattern[str]:
        """Pattern for process IDs and wording that must not appear in product repos."""
        parts = [r"\b" + self.id_pattern() + r"\b", *LEAK_WORDING]
        return re.compile("|".join(parts))

    def git_location(self, key_or_repo: Any) -> tuple[Optional[Path], Optional[str]]:
        """(git top-level, subdir inside it) of a repo entry; subdir is "" at the top-level, (None, None) outside git."""
        r = self.repo(key_or_repo) if isinstance(key_or_repo, str) else key_or_repo
        if r is None:
            raise ProfileError(f"unknown repo '{key_or_repo}'")
        path = self.resolve_path(r["path"])
        top = git_toplevel(path)
        if top is None:
            return None, None
        sub = os.path.relpath(path, top)
        return top, ("" if sub == "." else Path(sub).as_posix())

    def to_json(self) -> dict[str, Any]:
        out = copy.deepcopy(self.data)
        for r in out["repos"]:
            res = resolve_stack_skills(r)
            r["stack_skills"] = res["skills"]
            r["stack_skill"] = res["skills"][-1] if res["skills"] else None  # top layer; kept for 0.2 callers
            r["stacks"] = res["stacks"]
            top, sub = self.git_location(r)
            r["git_root"] = str(top) if top else None
            r["git_subdir"] = sub
        out["_resolved"] = {
            "profile": str(self.path) if self.path else None,
            "project_root": str(self.project_root),
            "work_root": str(self.work_root),
            "repos": {r["key"]: str(self.resolve_path(r["path"])) for r in self.repos},
            "leak_regex": self.leak_regex().pattern,
        }
        return out

    def dumps(self) -> str:
        return json.dumps(self.to_json(), indent=2, ensure_ascii=False)


# ---------------------------------------------------------------- git

def git_toplevel(path: Path) -> Optional[Path]:
    """Top-level folder of the git work tree that contains `path`, or None (missing folder, no git, not in a work
    tree). A repo entry may point to a subproject folder inside a checkout; several entries may share one checkout."""
    path = Path(path)
    if not path.is_dir():
        return None
    try:
        res = subprocess.run(["git", "-C", str(path), "rev-parse", "--show-toplevel"],
                             capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = res.stdout.strip()
    return Path(out).resolve() if res.returncode == 0 and out else None


def git_common_dir(path: Path) -> Optional[Path]:
    """The `.git` folder that a checkout and all its linked worktrees share, or None outside git."""
    if not Path(path).is_dir():
        return None
    try:
        res = subprocess.run(["git", "-C", str(path), "rev-parse", "--git-common-dir"],
                             capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = res.stdout.strip()
    return (Path(path) / out).resolve() if res.returncode == 0 and out else None


def main_checkout(path: Path) -> Optional[Path]:
    """For a path in a linked worktree: the main checkout it belongs to. None in the main checkout or outside git."""
    common, top = git_common_dir(path), git_toplevel(path)
    if common is None or top is None or common.name != ".git" or common.parent == top:
        return None
    return common.parent


# ---------------------------------------------------------------- stack skills

def local_stack_skill(stack: str) -> str:
    """Name of the project-local skill for a stack without a built-in pack: `stack-<name>`."""
    return f"stack-{stack}"


def _as_list(v: Any) -> list[str]:
    if v is None:
        return []
    return [v] if isinstance(v, str) else list(v)


def stack_names(repo: dict[str, Any]) -> list[str]:
    """The `stack` value of a repo as a list (a string becomes a one-element list; empty means `other`)."""
    names = [n for n in _as_list(repo.get("stack")) if n]
    return names or [STACK_OTHER]


def expand_stacks(names: list[str]) -> list[str]:
    """Implied base stacks added before each layer, duplicates dropped (base → top)."""
    out: list[str] = []

    def add(n: str) -> None:
        for base in STACK_IMPLIES.get(n, ()):
            add(base)
        if n not in out:
            out.append(n)

    for n in names:
        if n != STACK_OTHER:
            add(n)
    return out


def resolve_stack_skills(repo: dict[str, Any]) -> dict[str, Any]:
    """Which skills a WP in this repo loads, base first (CONVENTIONS §7). Returns
    {"skills": [names], "entries": [{"skill", "kind", "stack"}], "stacks": [expanded stack names],
     "kind": "explicit" | "resolved" | "none"}.
    `stack_skill` (string or list) overrides everything; else per expanded stack name: built-in pack, or the
    project-local skill `stack-<name>`; `other` alone loads no skill. Entry kinds: explicit | builtin | local."""
    stacks = expand_stacks(stack_names(repo))
    explicit = [x.strip() for x in _as_list(repo.get("stack_skill")) if x and x.strip()]
    if explicit:
        entries = [{"skill": sk, "kind": "explicit", "stack": None} for sk in dict.fromkeys(explicit)]
        kind = "explicit"
    else:
        entries = [{"skill": BUILTIN_STACK_SKILLS[n], "kind": "builtin", "stack": n} if n in BUILTIN_STACK_SKILLS
                   else {"skill": local_stack_skill(n), "kind": "local", "stack": n} for n in stacks]
        kind = "resolved" if entries else "none"
    return {"skills": [e["skill"] for e in entries], "entries": entries, "stacks": stacks, "kind": kind}


def stack_label(repo: dict[str, Any]) -> str:
    """The `stack` value as written in the profile, for display: `nextjs` or `typescript, react`."""
    return ", ".join(stack_names(repo))


def local_skill_file(project_root: Path, skill: str) -> Path:
    """Where a project-local skill (no `plugin:` prefix) lives: `.claude/skills/<skill>/SKILL.md`."""
    return Path(project_root) / ".claude" / "skills" / skill / "SKILL.md"


# ---------------------------------------------------------------- validation

def _type_name(t: Any) -> str:
    return {str: "a string", bool: "true/false", int: "an integer", list: "a list", dict: "a table"}.get(t, str(t))


def _validate(d: dict[str, Any]) -> None:
    errors: list[str] = []
    for sec, key in REQUIRED:
        v = d.get(sec, {}).get(key) if isinstance(d.get(sec), dict) else None
        if not isinstance(v, str) or not v.strip():
            errors.append(f"missing required key [{sec}] {key}")
    for sec, default in DEFAULTS.items():
        if not isinstance(d.get(sec), type(default)):
            errors.append(f"[{sec}] must be {_type_name(type(default))}")
            continue
        if isinstance(default, dict):
            for key, dv in default.items():
                if dv is None or key not in d[sec]:
                    continue
                v = d[sec][key]
                want = type(dv)
                ok = isinstance(v, want) and not (want is int and isinstance(v, bool))
                if not ok:
                    errors.append(f"[{sec}] {key} must be {_type_name(want)}")
    if errors:
        raise ProfileError("; ".join(errors))

    for team in TEAMS:
        if not re.fullmatch(r"[A-Z][A-Z0-9]{0,4}", d["ids"][team]):
            errors.append(f"[ids] {team} must be 1-5 uppercase letters/digits starting with a letter")
    if d["ids"]["build"] == d["ids"]["office"]:
        errors.append("[ids] build and office need different prefixes")
    if d["guardrails"]["read_max_lines"] <= 0:
        errors.append("[guardrails] read_max_lines must be positive")
    seen: set[str] = set()
    for i, r in enumerate(d["repos"]):
        label = f"[[repos]] #{i + 1}"
        if not isinstance(r, dict):
            errors.append(f"{label} must be a table")
            continue
        for key in ("key", "path"):
            if not isinstance(r.get(key), str) or not r[key].strip():
                errors.append(f"{label}: missing required key {key}")
        k = r.get("key")
        if isinstance(k, str):
            if k in seen:
                errors.append(f"{label}: duplicate key '{k}'")
            seen.add(k)
            label = f"[[repos]] {k}"
        if "stack" in r:
            st = r["stack"]
            names = [st] if isinstance(st, str) else st
            if not isinstance(names, list) or not names \
                    or not all(isinstance(n, str) and STACK_NAME_RE.fullmatch(n) for n in names):
                errors.append(f"{label}: stack must be a lowercase kebab-case name (e.g. go, jvm-gradle), a "
                              f"non-empty list of such names (e.g. [\"typescript\", \"react\"]) or other")
            elif STACK_OTHER in names and len(names) > 1:
                errors.append(f"{label}: stack other cannot be combined with other stacks")
        sk = r.get("stack_skill")
        sks = [sk] if isinstance(sk, str) else sk
        if sk is not None and (not isinstance(sks, list)
                               or not all(isinstance(x, str) and (not x or SKILL_NAME_RE.fullmatch(x)) for x in sks)):
            errors.append(f"{label}: stack_skill must be a skill name like stack-go or my-plugin:go, "
                          f"or a list of them")
        for key in ("rules", "docs"):
            if key in r and not isinstance(r[key], list):
                errors.append(f"{label}: {key} must be a list")
        gh = r.get("github")
        if gh and (not isinstance(gh, str) or not re.fullmatch(r"[\w.-]+/[\w.-]+", gh)):
            errors.append(f"{label}: github must look like owner/repo")
    if d["loop"]["enforce"] not in ENFORCE:
        errors.append(f"[loop] enforce must be one of: {', '.join(ENFORCE)}")
    for name, models in d["harness"].items():
        if name not in HARNESSES:
            errors.append(f"[harness.{name}] is unknown, use one of: {', '.join(HARNESSES)}")
        elif not isinstance(models, dict) or not all(isinstance(v, str) for v in models.values()):
            errors.append(f"[harness.{name}] must map {', '.join(HARNESS_TIERS)} or a role to a model name")
    errors += _gate_errors(d["gates"], seen) + _bot_errors(d["review_bots"])
    if errors:
        raise ProfileError("; ".join(errors))


def _entry_errors(label: str, entry: Any, defaults: dict[str, Any], required: tuple[str, ...]) -> list[str]:
    """Unknown keys, wrong types and missing keys of one [[…]] entry."""
    if not isinstance(entry, dict):
        return [f"{label} must be a table"]
    out = [f"{label}: unknown key {k}" for k in entry if k not in defaults]
    for k, dv in defaults.items():
        if k in entry and (not isinstance(entry[k], type(dv)) or isinstance(entry[k], bool)):
            out.append(f"{label}: {k} must be {_type_name(type(dv))}")
    return out + [f"{label}: missing required key {k}" for k in required if not entry.get(k)]


def _gate_errors(gates: list[Any], repo_keys: set[str]) -> list[str]:
    out: list[str] = []
    taken: dict[str, set[str]] = {}
    for i, g in enumerate(gates):
        label = f"[[gates]] {g.get('name') or f'#{i + 1}'}" if isinstance(g, dict) else f"[[gates]] #{i + 1}"
        bad = _entry_errors(label, g, GATE_DEFAULTS, ("name", "run"))
        if bad:
            out += bad
            continue
        if not STACK_NAME_RE.fullmatch(g["name"]):
            out.append(f"{label}: name must be lowercase kebab-case")
        for k, choices in GATE_CHOICES.items():
            if g.get(k, choices[0]) not in choices:
                out.append(f"{label}: {k} must be one of: {', '.join(choices)}")
        if not all(isinstance(x, str) for x in g.get("files", [])):
            out.append(f"{label}: files must be a list of patterns")
        if g.get("timeout", 1) <= 0:
            out.append(f"{label}: timeout must be positive")
        repo = g.get("repo", "")
        if repo and repo not in repo_keys:
            out.append(f"{label}: repo '{repo}' is no [[repos]] key")
        used = taken.setdefault(g["name"], set())
        if repo in used or (used and (not repo or "" in used)):
            out.append(f"{label}: exists twice for the same repo")
        used.add(repo)
    return out


def _bot_errors(bots: list[Any]) -> list[str]:
    out: list[str] = []
    for i, b in enumerate(bots):
        label = f"[[review_bots]] {b.get('name') or f'#{i + 1}'}" if isinstance(b, dict) else f"[[review_bots]] #{i + 1}"
        bad = _entry_errors(label, b, BOT_DEFAULTS, ("name",))
        out += bad
        if bad:
            continue
        if not b.get("login") and not b.get("ignore"):
            out.append(f"{label}: needs login or ignore")
        try:
            re.compile(b.get("ignore", ""))
        except re.error as e:
            out.append(f"{label}: ignore is no valid pattern: {e}")
    return out


def load(explicit: Optional[str] = None, start: Optional[str] = None) -> Profile:
    """Discover and load; raises ProfileError when none is found."""
    p = Profile.for_checkout(Path(start or os.getcwd()), explicit)
    if p is None:
        raise ProfileError(f"no {PROFILE_DIR}/{PROFILE_FILE} found from {start or os.getcwd()} upwards "
                           f"(run the agent-hq init skill, or pass --profile / set {ENV_PROFILE})")
    return p
