"""Tests for guard_nextjs.py (feeds sample hook JSON). Run: python3 -m unittest (or pytest) in this folder."""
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
_spec = importlib.util.spec_from_file_location("stack_nextjs_guard", HERE / "guard_nextjs.py")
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
path = "web"          # the Next.js app
stack = "nextjs-pnpm"

[[repos]]
key = "api"
path = 'api'
stack = "python-uv"
"""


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
        (self.dir / "web" / "src").mkdir(parents=True)
        (self.dir / "api").mkdir()
        (self.dir / ".agent-hq").mkdir()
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
        "pnpm test",
        "pnpm run test",
        "pnpm test -- --coverage",
        "npm test",
        "pnpm coverage",
        "pnpm run coverage --silent",
        "pnpm format",
        "pnpm run format",
        "pnpm exec prettier --write .",
        "npx prettier --write ./",
        "pnpm exec vitest",
        "pnpm exec vitest run",
        "pnpm vitest run --coverage",
        "npx vitest run",
        "vitest run",
        "pnpm exec vitest run -t 'renders title'",           # a name filter still collects every file
        "pnpm exec vitest run tests/unit",
        "pnpm exec vitest run ./tests/unit/",
        "pnpm exec vitest run tests/unit/chat",
        "pnpm exec vitest run tests/integration",
        "pnpm exec vitest run tests",
        "pnpm exec vitest run .",
        "pnpm exec vitest run src",
        'pnpm exec vitest run "tests/unit"',
        "pnpm test tests/unit/chat",
        "pnpm exec vitest run --dir tests/unit",
        "pnpm exec vitest related --run",
        "pnpm exec tsc --noEmit && pnpm test",
        "pnpm test 2>&1 | tail -20",
        "CI=1 pnpm test",
    ]
    ALLOWED = [
        "pnpm exec vitest related --run src/a.ts src/b.tsx",
        "pnpm exec vitest run tests/unit/chat/Composer.test.tsx",
        "pnpm exec vitest run src/components/Button.test.tsx --coverage --coverage.include=src/components/Button.tsx",
        "pnpm exec vitest run Composer",
        "pnpm exec vitest run tests/unit/chat/composer",        # deeper than tests/unit/<area>
        "pnpm test src/a.test.ts",
        "pnpm exec prettier --write src/a.ts",
        "pnpm exec prettier --check .",
        "pnpm run format:check",
        "pnpm test:e2e",
        "pnpm lint",
        "pnpm exec tsc --noEmit",
        "pnpm install",
        "git commit -m 'chore: never run pnpm test'",
        "echo pnpm test",
        "cat <<'EOF' > notes.md\npnpm test\nEOF",
    ]

    def test_denied(self):
        for cmd in self.DENIED:
            with self.subTest(cmd=cmd):
                out = self.ev(cmd)
                self.assertIsNotNone(out)
                h = out["hookSpecificOutput"]
                self.assertEqual((h["hookEventName"], h["permissionDecision"]), ("PreToolUse", "deny"))
                self.assertTrue(h["permissionDecisionReason"].startswith("stack-nextjs-pnpm guard: "))

    def test_allowed(self):
        for cmd in self.ALLOWED:
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.ev(cmd))

    def test_reasons_suggest_scoped_run(self):
        r = self.ev("pnpm test")["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("pnpm exec vitest related --run", r)
        self.assertIn("AGENT_HQ_ALLOW_FULL_SUITE=1", r)
        r = self.ev("pnpm exec vitest run tests/unit/chat")["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("tests/unit/chat", r)
        r = self.ev("pnpm format")["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("prettier --write <files>", r)

    def test_overrides(self):
        self.assertIsNone(self.ev("AGENT_HQ_ALLOW_FULL_SUITE=1 pnpm test"))
        os.environ["AGENT_HQ_ALLOW_FULL_SUITE"] = "1"
        self.assertIsNone(self.ev("pnpm test"))

    def test_non_bash_passes(self):
        self.assertIsNone(G.evaluate({"tool_name": "Read", "cwd": self.web, "tool_input": {"file_path": "x"}}))


class ScopeTests(GuardTestCase):
    def test_profile_scopes_to_nextjs_repos(self):
        self.assertIsNotNone(self.ev("pnpm test", cwd=str(self.dir / "web" / "src")))
        self.assertIsNone(self.ev("pnpm test", cwd=str(self.dir / "api")))
        self.assertIsNone(self.ev("pnpm test", cwd=str(self.dir)))           # project root is no repo
        self.assertIsNotNone(self.ev("cd web && pnpm test", cwd=str(self.dir)))
        self.assertIsNotNone(self.ev("pnpm -C web test", cwd=str(self.dir)))
        self.assertIsNotNone(self.ev("pnpm --dir web exec vitest run", cwd=str(self.dir)))
        self.assertIsNone(self.ev("cd api && pnpm test", cwd=str(self.dir)))

    def test_profile_beats_lockfile(self):
        (self.dir / "api" / "pnpm-lock.yaml").write_text("")
        self.assertIsNone(self.ev("pnpm test", cwd=str(self.dir / "api")))

    def test_env_profile(self):
        other = self.dir / "elsewhere"
        other.mkdir()
        os.environ["AGENT_HQ_PROFILE"] = str(self.profile)
        self.profile.write_text(PROFILE.replace('path = "web"', f'path = "{other}"'))
        self.assertIsNotNone(self.ev("pnpm test", cwd=str(other)))

    def test_without_profile_uses_lockfile(self):
        self.profile.unlink()
        self.assertIsNone(self.ev("pnpm test"))
        (self.dir / "web" / "pnpm-lock.yaml").write_text("")
        self.assertIsNotNone(self.ev("pnpm test"))
        self.assertIsNotNone(self.ev("pnpm test", cwd=str(self.dir / "web" / "src")))

    def test_lockfile_search_stops_at_git_root(self):
        self.profile.unlink()
        (self.dir / "pnpm-lock.yaml").write_text("")
        (self.dir / "api" / ".git").mkdir()
        self.assertIsNone(self.ev("pnpm test", cwd=str(self.dir / "api")))
        self.assertIsNotNone(self.ev("pnpm test", cwd=str(self.dir / "web")))

    def test_line_scan_matches_toml(self):
        repos = G.profile_repos(self.profile)
        self.assertEqual(repos, [("web", "nextjs-pnpm"), ("api", "python-uv")])


class LineScanFallbackTests(GuardTestCase):
    """The profile is read without tomllib/tomli on Python 3.9/3.10."""

    def test_fallback_scan(self):
        real_import = __import__

        def no_toml(name, *a, **k):
            if name in ("tomllib", "tomli"):
                raise ModuleNotFoundError(name)
            return real_import(name, *a, **k)

        with mock.patch("builtins.__import__", side_effect=no_toml):
            self.assertEqual(G.profile_repos(self.profile), [("web", "nextjs-pnpm"), ("api", "python-uv")])


class MainTests(GuardTestCase):
    def run_hook(self, payload: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(HERE / "guard_nextjs.py")], input=payload, capture_output=True,
                              text=True, cwd=str(self.dir))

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
        self.assertEqual(entry["hooks"][0]["args"], ["${CLAUDE_PLUGIN_ROOT}/hooks/guard_nextjs.py"])


if __name__ == "__main__":
    unittest.main()
