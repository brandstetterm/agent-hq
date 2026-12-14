"""Tests for vault.py and _toml.py: temp project + temp vault, no network.

Run: python3 -m unittest discover -s plugins/kb-vault/scripts -p 'test_*.py'
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
VAULT = HERE / "vault.py"
sys.path.insert(0, str(HERE))
import _toml  # noqa: E402

PROFILE = """\
[project]
name = "Example"
owner = "Alex"

[work]
root = "kb/work"

[kb]
root = "kb"
exclude = ["Old"]

[[repos]]
key = "web"
path = "web"
github = "example-org/web"
base = "main"
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="kbvault-"))
        self.root = self.tmp / "proj"
        (self.root / ".agent-hq").mkdir(parents=True)
        self.profile = self.root / ".agent-hq" / "profile.toml"
        self.profile.write_text(PROFILE)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_vault(self, *args, ok=True):
        r = subprocess.run([sys.executable, str(VAULT), "--profile", str(self.profile), *args],
                           capture_output=True, text=True, cwd=str(self.tmp))
        if ok:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    @property
    def vault(self):
        return self.root / "kb"

    def write(self, rel, text):
        p = self.vault / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)


class InitTest(Base):
    def test_scaffold_is_idempotent_and_keeps_existing_files(self):
        self.write("Inbox/README.md", "mine\n")
        self.write(".gitignore", "custom\n")
        out = self.run_vault("init").stdout
        self.assertIn("[kb] already present", out)
        self.assertEqual((self.vault / "Inbox" / "README.md").read_text(), "mine\n")
        self.assertTrue((self.vault / "Home.md").exists())
        self.assertTrue((self.vault / "Meta" / "Templates" / "ADR Template.md").exists())
        self.assertFalse((self.vault / "Product" / "Feature Atlas").exists())  # atlas is the feature-atlas plugin's
        ignore = (self.vault / ".gitignore").read_text()
        self.assertTrue(ignore.startswith("custom\n") and ".obsidian/workspace*.json" in ignore)
        again = self.run_vault("init").stdout
        self.assertIn("created 0 files", again)
        self.assertEqual((self.vault / ".gitignore").read_text(), ignore)

    def test_adds_kb_table_when_missing(self):
        self.profile.write_text(PROFILE.split("[kb]")[0] + PROFILE.split('exclude = ["Old"]\n')[1])
        r = self.run_vault("init", ok=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--vault-root", r.stdout + r.stderr)
        dry = self.run_vault("init", "--vault-root", "notes", "--dry-run").stdout
        self.assertIn("would add [kb]", dry)
        self.assertNotIn("[kb]", self.profile.read_text())
        self.run_vault("init", "--vault-root", "notes")
        data = _toml.loads(self.profile.read_text())
        self.assertEqual(data["kb"], {"root": "notes"})
        self.assertEqual(len(data["repos"]), 1)
        self.assertTrue((self.root / "notes" / "Home.md").exists())
        out = self.run_vault("init", "--vault-root", "other").stdout  # second run: profile wins
        self.assertIn("ignored, the profile wins", out)
        self.assertEqual(self.profile.read_text().count("[kb]"), 1)

    def test_kb_without_root_gets_root_inserted(self):
        # the core profile template ships `[kb]` with commented-out keys
        self.profile.write_text(PROFILE.replace('root = "kb"\n', '# root = "notes"   # kb-vault\n'))
        r = self.run_vault("init", ok=False)
        self.assertIn("--vault-root", r.stdout + r.stderr)
        self.assertIn("would add [kb] root", self.run_vault("init", "--vault-root", "kb", "--dry-run").stdout)
        self.assertNotIn('\nroot = "kb"', self.profile.read_text())
        self.run_vault("init", "--vault-root", "kb")
        data = _toml.loads(self.profile.read_text())
        self.assertEqual(data["kb"]["root"], "kb")
        self.assertEqual(self.profile.read_text().count("[kb]"), 1)
        self.assertTrue((self.vault / "Home.md").exists())


class FindTest(Base):
    def setUp(self):
        super().setUp()
        self.write("Architecture/Streaming overview.md",
                   "---\ntype: note\nstatus: active\nupdated: 2026-01-01\n---\n# Streaming overview\n"
                   "How streaming works end to end.\n")
        self.write("Implementation Notes/Retry policy.md", "# Retry\nStreaming retries back off.\n")
        self.write("Meta/Templates/Note Template.md", "streaming placeholder\n")
        self.write(".obsidian/streaming.md", "streaming\n")
        self.write("Old/Streaming legacy.md", "streaming\n")
        self.write("work/build/topic.md", "streaming verdict draft\n")

    def test_find_ranks_and_skips_work_templates_hidden_and_excluded(self):
        out = self.run_vault("find", "streaming").stdout
        self.assertIn("## Vault notes (2 match", out)
        self.assertLess(out.index("Architecture/Streaming overview.md"), out.index("Implementation Notes/Retry policy.md"))
        self.assertIn("[type note, status active, updated 2026-01-01]", out)
        self.assertIn("    # Streaming overview", out)
        for hidden in ("work/build/topic.md", "Meta/Templates", ".obsidian", "Old/"):
            self.assertNotIn(hidden, out)

    def test_find_work_and_limit_and_all_terms(self):
        out = self.run_vault("find", "streaming", "--work").stdout
        self.assertIn("work/build/topic.md", out)
        out = self.run_vault("find", "streaming", "--limit", "1").stdout
        self.assertIn("(2 match, showing 1)", out)
        self.assertEqual(out.count("\n- "), 1)
        out = self.run_vault("find", "streaming back off").stdout
        self.assertIn("Retry policy.md", out)
        self.assertNotIn("Streaming overview", out)

    def test_find_needs_kb_root(self):
        self.profile.write_text(PROFILE.split("[kb]")[0])
        r = self.run_vault("find", "x", ok=False)
        self.assertIn("no [kb] root", r.stdout + r.stderr)


class TomlFallbackTest(unittest.TestCase):
    """Exercise the built-in parser directly, whatever library the interpreter has."""

    def parse(self, text):
        return _toml._Parser(textwrap.dedent(text)).parse()

    def test_profile_subset(self):
        d = self.parse(PROFILE + textwrap.dedent('''
            [devserver.env.web]
            PORT = "3001"   # comment
            [review]
            max_rounds = 3
            contract_pairs = [
              "web:a.ts <-> api:b.py",  # trailing comma and comment
            ]
            [guardrails]
            enabled = true
            ratio = 0.5
            lit = 'C:\\no\\escape'
            esc = "tab\\there \\u00e9"
            inline = {a = 1, "b c" = [1, 2], d.e = false}
            when = 2026-01-02
            text = """
            two
            lines"""
            '''))
        self.assertEqual(d["kb"], {"root": "kb", "exclude": ["Old"]})
        self.assertEqual([r["key"] for r in d["repos"]], ["web"])
        self.assertEqual(d["devserver"]["env"]["web"], {"PORT": "3001"})
        self.assertEqual(d["review"], {"max_rounds": 3, "contract_pairs": ["web:a.ts <-> api:b.py"]})
        g = d["guardrails"]
        self.assertIs(g["enabled"], True)
        self.assertEqual(g["ratio"], 0.5)
        self.assertEqual(g["lit"], "C:\\no\\escape")
        self.assertEqual(g["esc"], "tab\there \u00e9")
        self.assertEqual(g["inline"], {"a": 1, "b c": [1, 2], "d": {"e": False}})
        self.assertEqual(g["when"], "2026-01-02")
        self.assertEqual(g["text"], "two\nlines")

    def test_matches_stdlib_when_available(self):
        try:
            import tomllib  # type: ignore
        except ImportError:
            self.skipTest("tomllib not available")
        self.assertEqual(self.parse(PROFILE), tomllib.loads(PROFILE))

    def test_errors(self):
        for bad in ('a = "open\n', "[t]\n[t]\n", "a = 1\na = 2\n", "a = [1 2]\n", "= 1\n"):
            with self.assertRaises(_toml.TOMLDecodeError, msg=bad):
                self.parse(bad)


if __name__ == "__main__":
    unittest.main()
