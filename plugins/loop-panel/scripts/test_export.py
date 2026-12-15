"""Tests for export.py. Run: python3 -m unittest discover -s plugins/loop-panel/scripts"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import export as ex  # noqa: E402


class Find(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.tmp = Path(t.name).resolve()
        (self.tmp / "plugins").mkdir()
        for p in (mock.patch.object(ex, "__file__", str(self.tmp / "cache/loop-panel/0.1.0/scripts/export.py")),
                  mock.patch.dict(os.environ, {"AGENT_HQ_PLUGIN_DIRS": ""})):
            p.start()
            self.addCleanup(p.stop)

    def core(self, name):
        (self.tmp / name / "scripts").mkdir(parents=True)
        (self.tmp / name / "scripts/loop.py").write_text("")
        return str(self.tmp / name)

    def test_the_install_of_this_project_wins(self):
        entries = [{"scope": "user", "installPath": self.core("user")},
                   {"scope": "project", "projectPath": str(self.tmp / "shop"), "installPath": self.core("shop-install")},
                   {"scope": "project", "projectPath": str(self.tmp / "other"), "installPath": self.core("other-install")}]
        (self.tmp / "plugins/installed_plugins.json").write_text(json.dumps({"plugins": {"agent-hq@agent-hq": entries}}))
        at = lambda p: ex.find_loop(self.tmp / p, self.tmp).parents[1].name  # noqa: E731
        self.assertEqual((at("shop/web"), at("elsewhere")), ("shop-install", "user"))

    def test_nothing_installed_or_too_old(self):
        self.assertIsNone(ex.find_loop(self.tmp, self.tmp))

    def test_a_clone_is_found_and_run(self):
        shop = self.tmp / "shop"
        (shop / ".agent-hq").mkdir(parents=True)
        (shop / ".agent-hq/profile.toml").write_text('[project]\nname = "s"\nowner = "o"\n[work]\nroot = "n"\n')
        env = {k: v for k, v in os.environ.items() if not k.startswith(("AGENT_HQ_", "CLAUDE"))}
        script = Path(__file__).resolve().parent / "export.py"
        r = subprocess.run([sys.executable, str(script)], cwd=str(shop), env=env, capture_output=True, text=True)
        self.assertIn("feature", json.loads(r.stdout)["flows"], r.stderr)


if __name__ == "__main__":
    unittest.main()
