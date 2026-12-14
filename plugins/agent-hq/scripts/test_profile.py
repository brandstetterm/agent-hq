"""Tests for profile.py. Run: python3 -m unittest (or pytest) in this folder."""
from __future__ import annotations

import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_spec = importlib.util.spec_from_file_location("agent_hq_profile", Path(__file__).resolve().parent / "profile.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)  # type: ignore[union-attr]

MINIMAL = '''
[project]
name = "Example"
owner = "Alex"

[work]
root = "notes/work"
'''

FULL = MINIMAL + '''
[ids]
build = "FX"
office = "OP"

[github]
org = "example-org"

[[repos]]
key = "web"
path = "web"
github = "example-org/web"
stack = "nextjs"

[[repos]]
key = "api"
path = "services/api"
stack = "python"
base = "develop"

[guardrails]
read_max_lines = 250
'''


class ProfileTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.env = mock.patch.dict(os.environ, {}, clear=False)
        self.env.start()
        os.environ.pop(P.ENV_PROFILE, None)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def write(self, text: str, where: Path = None) -> Path:
        d = (where or self.root) / ".agent-hq"
        d.mkdir(parents=True, exist_ok=True)
        p = d / "profile.toml"
        p.write_text(text)
        return p


class DiscoveryTests(ProfileTestCase):
    def test_walks_up_from_start(self):
        p = self.write(MINIMAL)
        sub = self.root / "a" / "b"
        sub.mkdir(parents=True)
        self.assertEqual(P.find_profile(start=str(sub)), p)

    def test_none_when_missing(self):
        self.assertIsNone(P.find_profile(start=str(self.root)))
        self.assertIsNone(P.Profile.discover(start=str(self.root)))
        with self.assertRaises(P.ProfileError) as cm:
            P.load(start=str(self.root))
        self.assertIn("init", str(cm.exception))

    def test_explicit_beats_env_beats_walk(self):
        walk = self.write(MINIMAL)
        other = self.root / "elsewhere.toml"
        other.write_text(MINIMAL)
        envp = self.root / "env.toml"
        envp.write_text(MINIMAL)
        os.environ[P.ENV_PROFILE] = str(envp)
        self.assertEqual(P.find_profile(start=str(self.root)), envp.resolve())
        self.assertEqual(P.find_profile(str(other), start=str(self.root)), other.resolve())
        del os.environ[P.ENV_PROFILE]
        self.assertEqual(P.find_profile(start=str(self.root)), walk)

    def test_explicit_missing_is_error(self):
        with self.assertRaises(P.ProfileError):
            P.find_profile(str(self.root / "nope.toml"))
        os.environ[P.ENV_PROFILE] = str(self.root / "nope.toml")
        with self.assertRaises(P.ProfileError):
            P.find_profile(start=str(self.root))


class DefaultsTests(ProfileTestCase):
    def test_minimal_fills_every_default(self):
        prof = P.Profile.load(self.write(MINIMAL))
        self.assertEqual(prof.project_root, self.root)
        self.assertEqual(prof.work_root, self.root / "notes" / "work")
        for section, default in P.DEFAULTS.items():
            if isinstance(default, dict):
                for key in default:
                    self.assertIn(key, prof.data[section], f"[{section}] {key}")
        self.assertEqual(prof.data["project"]["chat_language"], "en")
        self.assertEqual(prof.data["project"]["pr_language"], "en")
        self.assertTrue(prof.work_git)
        self.assertEqual(prof.id_prefixes(), {"build": "B", "office": "O"})
        self.assertEqual(prof.read_max_lines, 400)
        self.assertIn("Explore", prof.read_only_roles)
        self.assertIn("gh pr comment", prof.external_effects)
        self.assertEqual(prof.data["review"]["max_rounds"], 3)
        self.assertEqual(prof.data["worktree"]["dir"], ".worktrees")
        self.assertEqual(prof.repos, [])
        self.assertEqual(prof.org, "")

    def test_full_and_repo_helpers(self):
        prof = P.Profile.load(self.write(FULL))
        self.assertEqual(prof.id_prefix("build"), "FX")
        self.assertEqual(prof.read_max_lines, 250)
        web = prof.repo("web")
        self.assertEqual(web["github"], "example-org/web")
        self.assertEqual(web["base"], "main")  # repo default
        self.assertEqual(web["rules"], [])
        self.assertEqual(prof.repo("WEB")["key"], "web")
        self.assertIsNone(prof.repo("nope"))
        self.assertEqual(prof.repo_path("api"), self.root / "services" / "api")
        self.assertEqual(prof.repo("api")["base"], "develop")
        self.assertEqual(prof.repo_for_path(self.root / "services" / "api" / "x")["key"], "api")
        self.assertIsNone(prof.repo_for_path(self.root / "services"))
        with self.assertRaises(P.ProfileError):
            prof.id_prefix("ops")

    def test_leak_regex(self):
        rx = P.Profile.load(self.write(FULL)).leak_regex()
        for hit in ["see FX-014", "OP-120 follow-up", "WP-03 done", "WP02", "per D-122", "R-100 verdict",
                    "ledger #4", "Ledger #12", "design Rev 2", "review round", "Review-round 2", "decision round"]:
            self.assertTrue(rx.search(hit), hit)
        for clean in ["B-014", "BFX-0141", "fix layout", "HTTP-200", "UTF-8", "review the round trip",
                      "decisions", "WP-1", "XFX-123"]:
            self.assertFalse(rx.search(clean), clean)

    def test_json_dump_has_resolved_paths(self):
        prof = P.Profile.load(self.write(FULL))
        data = prof.to_json()
        self.assertEqual(data["_resolved"]["work_root"], str(self.root / "notes" / "work"))
        self.assertEqual(data["_resolved"]["repos"]["web"], str(self.root / "web"))
        self.assertIn("FX", data["_resolved"]["leak_regex"])
        self.assertIn('"owner": "Alex"', prof.dumps())

    def test_profile_outside_agent_hq_dir_uses_own_folder(self):
        p = self.root / "custom.toml"
        p.write_text(MINIMAL)
        self.assertEqual(P.Profile.load(p).project_root, self.root)

    def test_defaults_profile_for_bare_root(self):
        prof = P.Profile.defaults(self.root)
        self.assertEqual(prof.work_root, self.root)
        self.assertEqual(prof.id_prefix("office"), "O")


class StackSkillTests(ProfileTestCase):
    REPOS = MINIMAL + '''
[[repos]]
key = "explicit"
path = "a"
stack = "go"
stack_skill = "my-plugin:go"

[[repos]]
key = "web"
path = "web"
stack = "nextjs"

[[repos]]
key = "api"
path = "api"
stack = "python"

[[repos]]
key = "misc"
path = "misc"

[[repos]]
key = "svc"
path = "svc"
stack = "jvm-gradle"

[[repos]]
key = "override"
path = "o"
stack = "python"
stack_skill = "stack-python-custom"

[[repos]]
key = "legacy"
path = "legacy"
stack = "nextjs-pnpm"

[[repos]]
key = "legacy-py"
path = "legacy-py"
stack = "python-uv"

[[repos]]
key = "multi"
path = "multi"
stack = ["typescript", "react"]

[[repos]]
key = "layer"
path = "layer"
stack = ["typescript", "my-layer"]

[[repos]]
key = "skills"
path = "skills"
stack = "typescript"
stack_skill = ["stack-typescript:typescript", "my-plugin:ui"]
'''
    TS = "stack-typescript:typescript"
    REACT = "stack-react:react"
    NEXT = "stack-nextjs:nextjs"

    def test_any_kebab_case_stack_is_valid(self):
        for name in ("go", "jvm-gradle", "flutter", "node-npm", "rust", "other", "python3"):
            P.Profile.load(self.write(MINIMAL + f"[[repos]]\nkey = 'a'\npath = 'a'\nstack = '{name}'\n"))

    def test_resolution_rules(self):
        prof = P.Profile.load(self.write(self.REPOS))
        # 1. explicit stack_skill wins, also over a built-in stack
        self.assertEqual(prof.stack_skills("explicit"), ["my-plugin:go"])
        self.assertEqual(prof.stack_skills("override"), ["stack-python-custom"])
        self.assertEqual(P.resolve_stack_skills(prof.repo("explicit"))["kind"], "explicit")
        # 2. built-ins, layers expanded base first
        self.assertEqual(prof.stack_skills("web"), [self.TS, self.REACT, self.NEXT])
        self.assertEqual(prof.stack_skills("api"), ["stack-python:python"])
        self.assertEqual([e["kind"] for e in P.resolve_stack_skills(prof.repo("web"))["entries"]], ["builtin"] * 3)
        # 3. other (also the default) -> no skill
        self.assertEqual(prof.stack_skills("misc"), [])
        self.assertIsNone(prof.stack_skill("misc"))
        self.assertEqual(P.resolve_stack_skills(prof.repo("misc"))["kind"], "none")
        # 4. any other name -> project-local stack-<name>
        self.assertEqual(prof.stack_skills("svc"), ["stack-jvm-gradle"])
        self.assertEqual(P.resolve_stack_skills(prof.repo("svc"))["entries"][0]["kind"], "local")
        self.assertEqual(P.local_skill_file(self.root, "stack-jvm-gradle"),
                         self.root / ".claude" / "skills" / "stack-jvm-gradle" / "SKILL.md")
        with self.assertRaises(P.ProfileError):
            prof.stack_skills("nope")

    def test_layers_and_lists(self):
        prof = P.Profile.load(self.write(self.REPOS))
        self.assertEqual(prof.stack_skills("multi"), [self.TS, self.REACT])
        # a project-local layer on a built-in base
        self.assertEqual(prof.stack_skills("layer"), [self.TS, "stack-my-layer"])
        self.assertEqual(P.resolve_stack_skills(prof.repo("layer"))["stacks"], ["typescript", "my-layer"])
        # explicit list kept in order
        self.assertEqual(prof.stack_skills("skills"), [self.TS, "my-plugin:ui"])
        # stack_skill (singular) is the top layer
        self.assertEqual(prof.stack_skill("web"), self.NEXT)

    def test_expand_stacks(self):
        self.assertEqual(P.expand_stacks(["react"]), ["typescript", "react"])
        self.assertEqual(P.expand_stacks(["nextjs", "typescript", "react"]), ["typescript", "react", "nextjs"])
        self.assertEqual(P.expand_stacks(["python", "nextjs"]), ["python", "typescript", "react", "nextjs"])
        self.assertEqual(P.expand_stacks(["other"]), [])
        self.assertEqual(P.expand_stacks(["nextjs-pnpm"]), ["typescript", "react", "nextjs"])

    def test_legacy_aliases(self):
        prof = P.Profile.load(self.write(self.REPOS))
        self.assertEqual(prof.stack_skills("legacy"), [self.TS, self.REACT, self.NEXT])
        self.assertEqual(prof.stack_skills("legacy-py"), ["stack-python:python"])
        self.assertEqual(P.resolve_stack_skills(prof.repo("legacy"))["legacy"], {"nextjs-pnpm": "nextjs"})
        self.assertEqual(P.resolve_stack_skills(prof.repo("web"))["legacy"], {})

    def test_empty_stack_skill_falls_through(self):
        prof = P.Profile.load(self.write(MINIMAL + "[[repos]]\nkey = 'a'\npath = 'a'\nstack = 'go'\nstack_skill = ''\n"))
        self.assertEqual(prof.stack_skills("a"), ["stack-go"])
        prof = P.Profile.load(self.write(MINIMAL + "[[repos]]\nkey = 'a'\npath = 'a'\nstack = 'go'\nstack_skill = []\n"))
        self.assertEqual(prof.stack_skills("a"), ["stack-go"])

    def test_stack_label(self):
        self.assertEqual(P.stack_label({"stack": ["typescript", "react"]}), "typescript, react")
        self.assertEqual(P.stack_label({"stack": "nextjs"}), "nextjs")
        self.assertEqual(P.stack_label({}), "other")

    def test_json_has_resolved_stack_skills(self):
        data = P.Profile.load(self.write(self.REPOS)).to_json()
        repos = {r["key"]: r for r in data["repos"]}
        self.assertEqual(repos["web"]["stack_skills"], [self.TS, self.REACT, self.NEXT])
        self.assertEqual(repos["web"]["stack_skill"], self.NEXT)
        self.assertEqual(repos["web"]["stacks"], ["typescript", "react", "nextjs"])
        self.assertEqual(repos["multi"]["stack"], ["typescript", "react"])
        self.assertEqual(repos["misc"]["stack_skills"], [])
        self.assertIsNone(repos["misc"]["stack_skill"])
        self.assertEqual(repos["legacy-py"]["stack_skills"], ["stack-python:python"])
        self.assertEqual(repos["explicit"]["stack_skills"], ["my-plugin:go"])


MONOREPO = MINIMAL + '''
[[repos]]
key = "web"
path = "mono/apps/web"
github = "example-org/mono"

[[repos]]
key = "worker"
path = "mono/services/worker"
github = "example-org/mono"

[[repos]]
key = "mono"
path = "mono"

[[repos]]
key = "loose"
path = "loose"

[[repos]]
key = "gone"
path = "missing"
'''


class GitLocationTests(ProfileTestCase):
    """Repo entries may point to subproject folders inside one git checkout."""

    def setUp(self):
        super().setUp()
        cfg = self.root / "gitconfig"
        cfg.write_text("[init]\n\tdefaultBranch = main\n")
        os.environ.update({"GIT_CONFIG_GLOBAL": str(cfg), "GIT_CONFIG_NOSYSTEM": "1"})
        self.mono = self.root / "mono"
        for sub in ("apps/web", "services/worker"):
            (self.mono / sub).mkdir(parents=True)
        subprocess.run(["git", "-C", str(self.mono), "init", "-q"], check=True)
        (self.root / "loose").mkdir()

    def profile(self):
        return P.Profile.load(self.write(MONOREPO))

    def test_git_toplevel(self):
        self.assertEqual(P.git_toplevel(self.mono / "apps" / "web"), self.mono)
        self.assertEqual(P.git_toplevel(self.mono), self.mono)
        self.assertIsNone(P.git_toplevel(self.root / "loose"))
        self.assertIsNone(P.git_toplevel(self.root / "missing"))

    def test_git_location_per_repo(self):
        prof = self.profile()
        self.assertEqual(prof.git_location("web"), (self.mono, "apps/web"))
        self.assertEqual(prof.git_location("worker"), (self.mono, "services/worker"))
        self.assertEqual(prof.git_location("mono"), (self.mono, ""))
        self.assertEqual(prof.git_location("loose"), (None, None))
        self.assertEqual(prof.git_location("gone"), (None, None))
        with self.assertRaises(P.ProfileError):
            prof.git_location("nope")

    def test_json_has_git_root_and_subdir(self):
        prof = self.profile()
        repos = {r["key"]: r for r in prof.to_json()["repos"]}
        self.assertEqual(repos["web"]["git_root"], str(self.mono))
        self.assertEqual(repos["web"]["git_subdir"], "apps/web")
        self.assertEqual(repos["worker"]["git_root"], str(self.mono))
        self.assertEqual(repos["mono"]["git_subdir"], "")
        self.assertIsNone(repos["loose"]["git_root"])
        self.assertIsNone(repos["loose"]["git_subdir"])
        self.assertEqual(prof.repo_for_path(self.mono / "apps" / "web" / "x.ts")["key"], "web")


class ValidationTests(ProfileTestCase):
    def assertInvalid(self, text: str, *fragments: str):
        with self.assertRaises(P.ProfileError) as cm:
            P.Profile.load(self.write(text))
        for f in fragments:
            self.assertIn(f, str(cm.exception))

    def test_required_keys(self):
        self.assertInvalid("[project]\nname = 'x'\n", "[project] owner", "[work] root")
        self.assertInvalid("", "[project] name", "[project] owner", "[work] root")
        self.assertInvalid(MINIMAL.replace('name = "Example"', 'name = ""'), "[project] name")

    def test_types(self):
        self.assertInvalid(MINIMAL + "[guardrails]\nread_max_lines = 'many'\n", "read_max_lines must be an integer")
        self.assertInvalid(MINIMAL.replace("[work]", "[work]\ngit = 'yes'"), "[work] git must be true/false")
        self.assertInvalid(MINIMAL + "[guardrails]\nread_max_lines = true\n", "read_max_lines")
        self.assertInvalid(MINIMAL + "[guardrails]\nread_max_lines = 0\n", "positive")
        self.assertInvalid("repos = 'web'\n" + MINIMAL, "[repos] must be a list")

    def test_ids(self):
        self.assertInvalid(MINIMAL + "[ids]\nbuild = 'b'\n", "[ids] build")
        self.assertInvalid(MINIMAL + "[ids]\nbuild = 'O'\n", "different prefixes")

    def test_repos(self):
        self.assertInvalid(MINIMAL + "[[repos]]\nkey = 'web'\n", "missing required key path")
        self.assertInvalid(MINIMAL + "[[repos]]\nkey = 'a'\npath = 'a'\n[[repos]]\nkey = 'a'\npath = 'b'\n",
                           "duplicate key 'a'")
        self.assertInvalid(MINIMAL + "[[repos]]\nkey = 'a'\npath = 'a'\nstack = 'Rails'\n", "kebab-case")
        self.assertInvalid(MINIMAL + "[[repos]]\nkey = 'a'\npath = 'a'\nstack = 'jvm_gradle'\n", "kebab-case")
        self.assertInvalid(MINIMAL + "[[repos]]\nkey = 'a'\npath = 'a'\nstack = 3\n", "kebab-case")
        self.assertInvalid(MINIMAL + "[[repos]]\nkey = 'a'\npath = 'a'\nstack_skill = 'a b'\n", "stack_skill")
        self.assertInvalid(MINIMAL + "[[repos]]\nkey = 'a'\npath = 'a'\nstack_skill = 1\n", "stack_skill")
        self.assertInvalid(MINIMAL + "[[repos]]\nkey = 'a'\npath = 'a'\nstack_skill = ['ok', 'a b']\n", "stack_skill")
        self.assertInvalid(MINIMAL + "[[repos]]\nkey = 'a'\npath = 'a'\nstack = []\n", "kebab-case")
        self.assertInvalid(MINIMAL + "[[repos]]\nkey = 'a'\npath = 'a'\nstack = ['typescript', 'React']\n",
                           "kebab-case")
        self.assertInvalid(MINIMAL + "[[repos]]\nkey = 'a'\npath = 'a'\nstack = ['typescript', 1]\n", "kebab-case")
        self.assertInvalid(MINIMAL + "[[repos]]\nkey = 'a'\npath = 'a'\nstack = ['other', 'python']\n",
                           "cannot be combined")
        self.assertInvalid(MINIMAL + "[[repos]]\nkey = 'a'\npath = 'a'\ngithub = 'nope'\n", "owner/repo")
        self.assertInvalid(MINIMAL + "[[repos]]\nkey = 'a'\npath = 'a'\nrules = 'CLAUDE.md'\n", "rules must be a list")

    def test_bad_toml_names_file(self):
        self.assertInvalid("[project\n", "invalid TOML", "profile.toml")

    def test_unknown_sections_are_kept(self):
        prof = P.Profile.load(self.write(MINIMAL + "[future]\nx = 1\n"))
        self.assertEqual(prof.data["future"], {"x": 1})


if __name__ == "__main__":
    unittest.main()
