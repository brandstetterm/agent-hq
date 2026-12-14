"""Tests for guard_typescript.py (feeds sample hook JSON). Run: python3 -m unittest (or pytest) in this folder."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("stack_typescript_guard", HERE / "guard_typescript.py")
G = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(G)  # type: ignore[union-attr]

PROFILE = """
[project]
name = "Example"
owner = "Alex"

[work]
root = "notes"

[[repos]]
key = "web"
path = "web"          # the web app
stack = ["nextjs"]

[[repos]]
key = "lib"
path = 'lib'
stack = "typescript"

[[repos]]
key = "ui"
path = "ui"
stack = "other"
stack_skill = "stack-react:react"

[[repos]]
key = "api"
path = 'api'
stack = "python"
"""

EXPECTED_REPOS = [("web", ["nextjs"], []), ("lib", ["typescript"], []), ("ui", ["other"], ["stack-react:react"]),
                  ("api", ["python"], [])]


def bash(command: str, cwd: str) -> dict:
    return {"session_id": "s", "cwd": cwd, "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": command}, "tool_use_id": "t"}


class GuardTestCase(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {})
        self.env.start()
        for k in ("AGENT_HQ_PROFILE", "AGENT_HQ_ALLOW_FULL_SUITE", "CLAUDE_PROJECT_DIR"):
            os.environ.pop(k, None)
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name).resolve()
        for d in ("web/src", "lib", "ui", "api", ".agent-hq"):
            (self.dir / d).mkdir(parents=True)
        self.profile = self.dir / ".agent-hq" / "profile.toml"
        self.profile.write_text(PROFILE)
        self.web = str(self.dir / "web")

    def tearDown(self):
        self.tmp.cleanup()
        self.env.stop()

    def ev(self, command: str, cwd: str = None):
        return G.evaluate(bash(command, cwd or self.web))


class RuleTests(GuardTestCase):
    DENIED = [
        # test scripts, every package manager
        "pnpm test",
        "pnpm run test",
        "pnpm test -- --coverage",
        "pnpm test -t 'renders title'",
        "npm test",
        "npm t",
        "npm run test",
        "npm run-script test",
        "yarn test",
        "yarn run test",
        "bun test",
        "bun run test",
        "pnpm coverage",
        "pnpm run coverage --silent",
        "pnpm run test:unit",
        "yarn test:coverage",
        "pnpm test tests/unit/chat",
        "npm test -- tests/unit",
        # formatting
        "pnpm format",
        "npm run format",
        "yarn format",
        "bun run format",
        "pnpm exec prettier --write .",
        "npx prettier --write ./",
        "npx prettier --write src",
        "prettier -w .",
        "pnpm exec biome format --write .",
        "npx @biomejs/biome check --write",
        "bunx biome lint --apply",
        "pnpm exec eslint --fix .",
        "npx eslint --fix",
        # vitest without files or on directories
        "pnpm exec vitest",
        "pnpm exec vitest run",
        "pnpm vitest run --coverage",
        "pnpm dlx vitest run",
        "npx vitest run",
        "npm exec vitest run",
        "npm exec -- vitest run",
        "yarn vitest run",
        "bunx vitest run",
        "bun x vitest run",
        "vitest run",
        "./node_modules/.bin/vitest run",
        "pnpm exec vitest run -t 'renders title'",           # a name filter still collects every file
        "pnpm exec vitest run tests/unit",
        "pnpm exec vitest run ./tests/unit/",
        "pnpm exec vitest run tests/unit/chat",
        "pnpm exec vitest run tests/integration",
        "pnpm exec vitest run tests",
        "pnpm exec vitest run .",
        "pnpm exec vitest run src",
        'pnpm exec vitest run "tests/unit"',
        "pnpm exec vitest run --dir tests/unit",
        "pnpm exec vitest related --run",
        # jest without files or on directories
        "npx jest",
        "jest",
        "jest --coverage",
        "yarn jest --ci",
        "pnpm exec jest -t 'renders title'",
        "npx jest tests/unit",
        "npx jest --rootDir src",
        "npx jest --testPathPattern=tests/unit",
        "npx jest --findRelatedTests",
        # chains, pipes, env prefixes
        "pnpm exec tsc --noEmit && pnpm test",
        "pnpm test 2>&1 | tail -20",
        "CI=1 npm test",
    ]
    ALLOWED = [
        "pnpm exec vitest related --run src/a.ts src/b.tsx",
        "pnpm exec vitest run tests/unit/chat/Composer.test.tsx",
        "pnpm exec vitest run src/components/Button.test.tsx --coverage --coverage.include=src/components/Button.tsx",
        "pnpm exec vitest run Composer",
        "pnpm exec vitest run tests/unit/chat/composer",        # deeper than tests/unit/<area>
        "pnpm exec vitest run --changed",
        "npx vitest run src/a.test.ts",
        "bunx vitest run src/a.test.ts",
        "npx jest --findRelatedTests src/a.ts src/b.ts",
        "npx jest src/a.test.ts",
        "yarn jest --onlyChanged",
        "npx jest --changedSince origin/main",
        "npx jest --testPathPattern=src/a.test.ts",
        "pnpm test src/a.test.ts",
        "npm test -- src/a.test.ts",
        "yarn test src/a.test.ts",
        "bun test src/a.test.ts",
        "pnpm exec prettier --write src/a.ts",
        "pnpm exec prettier --check .",
        "npx biome check .",
        "npx biome format --write src/a.ts",
        "pnpm exec eslint .",
        "pnpm exec eslint --fix src/a.ts",
        "pnpm run format:check",
        "pnpm test:e2e",
        "pnpm lint",
        "npm run lint",
        "pnpm exec tsc --noEmit",
        "pnpm install",
        "npm ci",
        "git commit -m 'chore: never run pnpm test'",
        "echo pnpm test",
        "echo prettier --write .",
        "cat <<'EOF' > notes.md\npnpm test\nEOF",
    ]

    def test_denied(self):
        for cmd in self.DENIED:
            with self.subTest(cmd=cmd):
                out = self.ev(cmd)
                self.assertIsNotNone(out)
                h = out["hookSpecificOutput"]
                self.assertEqual((h["hookEventName"], h["permissionDecision"]), ("PreToolUse", "deny"))
                self.assertTrue(h["permissionDecisionReason"].startswith("stack-typescript guard: "))

    def test_allowed(self):
        for cmd in self.ALLOWED:
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.ev(cmd))

    def test_reasons_suggest_scoped_run_per_manager(self):
        r = self.ev("pnpm test")["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("pnpm exec vitest related --run", r)
        self.assertIn("AGENT_HQ_ALLOW_FULL_SUITE=1", r)
        r = self.ev("npm test")["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("npx jest --findRelatedTests", r)
        r = self.ev("bun test")["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("bunx vitest related --run", r)
        r = self.ev("pnpm exec vitest run tests/unit/chat")["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("tests/unit/chat", r)
        r = self.ev("yarn format")["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("yarn prettier --write <files>", r)

    def test_overrides(self):
        self.assertIsNone(self.ev("AGENT_HQ_ALLOW_FULL_SUITE=1 pnpm test"))
        os.environ["AGENT_HQ_ALLOW_FULL_SUITE"] = "1"
        self.assertIsNone(self.ev("pnpm test"))

    def test_non_bash_passes(self):
        self.assertIsNone(G.evaluate({"tool_name": "Read", "cwd": self.web, "tool_input": {"file_path": "x"}}))


class ScopeTests(GuardTestCase):
    def test_profile_scopes_to_typescript_repos(self):
        self.assertIsNotNone(self.ev("pnpm test", cwd=str(self.dir / "web" / "src")))
        self.assertIsNotNone(self.ev("npm test", cwd=str(self.dir / "lib")))
        self.assertIsNotNone(self.ev("npm test", cwd=str(self.dir / "ui")))        # via stack_skill
        self.assertIsNone(self.ev("pnpm test", cwd=str(self.dir / "api")))
        self.assertIsNone(self.ev("pnpm test", cwd=str(self.dir)))           # project root is no repo
        self.assertIsNotNone(self.ev("cd web && pnpm test", cwd=str(self.dir)))
        self.assertIsNotNone(self.ev("pnpm -C web test", cwd=str(self.dir)))
        self.assertIsNotNone(self.ev("npm --prefix lib test", cwd=str(self.dir)))
        self.assertIsNotNone(self.ev("yarn --cwd web test", cwd=str(self.dir)))
        self.assertIsNotNone(self.ev("pnpm --dir web exec vitest run", cwd=str(self.dir)))
        self.assertIsNone(self.ev("cd api && pnpm test", cwd=str(self.dir)))

    def test_legacy_stack_name(self):
        self.profile.write_text(PROFILE.replace('stack = ["nextjs"]', 'stack = "nextjs-pnpm"'))
        self.assertIsNotNone(self.ev("pnpm test"))

    def test_profile_beats_lockfile(self):
        (self.dir / "api" / "package-lock.json").write_text("")
        self.assertIsNone(self.ev("npm test", cwd=str(self.dir / "api")))

    def test_env_profile(self):
        other = self.dir / "elsewhere"
        other.mkdir()
        os.environ["AGENT_HQ_PROFILE"] = str(self.profile)
        self.profile.write_text(PROFILE.replace('path = "web"', f'path = "{other}"'))
        self.assertIsNotNone(self.ev("pnpm test", cwd=str(other)))

    def test_without_profile_uses_any_lockfile(self):
        self.profile.unlink()
        self.assertIsNone(self.ev("pnpm test"))
        for lock in G.LOCKFILES:
            with self.subTest(lock=lock):
                f = self.dir / "web" / lock
                f.write_text("")
                self.assertIsNotNone(self.ev("npm test"))
                self.assertIsNotNone(self.ev("npm test", cwd=str(self.dir / "web" / "src")))
                f.unlink()

    def test_lockfile_search_stops_at_git_root(self):
        self.profile.unlink()
        (self.dir / "yarn.lock").write_text("")
        (self.dir / "api" / ".git").mkdir()
        self.assertIsNone(self.ev("yarn test", cwd=str(self.dir / "api")))
        self.assertIsNotNone(self.ev("yarn test", cwd=str(self.dir / "web")))

    def test_profile_repos(self):
        self.assertEqual(G.profile_repos(self.profile), EXPECTED_REPOS)


class LineScanFallbackTests(GuardTestCase):
    """The profile is read without tomllib/tomli on Python 3.9/3.10."""

    def test_fallback_scan(self):
        real_import = __import__

        def no_toml(name, *a, **k):
            if name in ("tomllib", "tomli"):
                raise ModuleNotFoundError(name)
            return real_import(name, *a, **k)

        with mock.patch("builtins.__import__", side_effect=no_toml):
            self.assertEqual(G.profile_repos(self.profile), EXPECTED_REPOS)


class MainTests(GuardTestCase):
    def run_hook(self, payload: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(HERE / "guard_typescript.py")], input=payload,
                              capture_output=True, text=True, cwd=str(self.dir))

    def test_deny_and_allow(self):
        res = self.run_hook(json.dumps(bash("pnpm test", self.web)))
        self.assertEqual(res.returncode, 0)
        self.assertEqual(json.loads(res.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
        res = self.run_hook(json.dumps(bash("pnpm lint", self.web)))
        self.assertEqual((res.returncode, res.stdout), (0, ""))

    def test_fails_open(self):
        for payload in ("garbage", "", "[1]"):
            res = self.run_hook(payload)
            self.assertEqual((res.returncode, res.stdout), (0, ""))

    def test_hooks_json(self):
        cfg = json.loads((HERE / "hooks.json").read_text())
        entry = cfg["hooks"]["PreToolUse"][0]
        self.assertEqual(entry["matcher"], "Bash")
        self.assertEqual(entry["hooks"][0]["command"], "python3")
        self.assertEqual(entry["hooks"][0]["args"], ["${CLAUDE_PLUGIN_ROOT}/hooks/guard_typescript.py"])


if __name__ == "__main__":
    unittest.main()
