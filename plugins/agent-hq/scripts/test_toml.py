"""Tests for the bundled TOML subset parser. Run: python3 -m unittest (or pytest) in this folder."""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

_spec = importlib.util.spec_from_file_location("agent_hq_toml", Path(__file__).resolve().parent / "_toml.py")
T = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(T)  # type: ignore[union-attr]

PROFILE = '''
# comment line
[project]
name = "Example"                 # trailing comment
context = 'Internal web app, ~10k users'
owner = "Alex \\"A\\" \\u00e9"

[work]
root = "notes/work"
git = true
commit_paths_only = false

[ids]
build = "B"

[[repos]]
key = "web"
path = "web"
rules = ["CLAUDE.md", ".claude/rules/*.md",]   # trailing comma
docs = []

[[repos]]
key = "api"
path = "api"
stack = "python-uv"

[devserver]
protected_ports = [
  3000,   # owner's server
  8_000,
]

[devserver.env.web]
PORT = "3100"

[review]
max_rounds = 3
ratio = 0.5
neg = -2
contract_pairs = [ "web:types/api.ts <-> api:app/schemas.py" ]

[external_effects]
ask = ["gh pr comment", 'gh api -X POST']

[models]
reviewer = "opus"
"quoted key" = { a = 1, b.c = "x" }
dotted.key = true
text = """
line1
line2"""
lit = \'\'\'C:\\raw\\path\'\'\'
'''


class TomlTests(unittest.TestCase):
    def test_profile_subset(self):
        d = T.loads(PROFILE)
        self.assertEqual(d["project"]["name"], "Example")
        self.assertEqual(d["project"]["context"], "Internal web app, ~10k users")
        self.assertEqual(d["project"]["owner"], 'Alex "A" \u00e9')
        self.assertIs(d["work"]["git"], True)
        self.assertIs(d["work"]["commit_paths_only"], False)
        self.assertEqual([r["key"] for r in d["repos"]], ["web", "api"])
        self.assertEqual(d["repos"][0]["rules"], ["CLAUDE.md", ".claude/rules/*.md"])
        self.assertEqual(d["repos"][0]["docs"], [])
        self.assertEqual(d["devserver"]["protected_ports"], [3000, 8000])
        self.assertEqual(d["devserver"]["env"], {"web": {"PORT": "3100"}})
        self.assertEqual(d["review"]["ratio"], 0.5)
        self.assertEqual(d["review"]["neg"], -2)
        self.assertEqual(d["review"]["contract_pairs"], ["web:types/api.ts <-> api:app/schemas.py"])
        self.assertEqual(d["external_effects"]["ask"][1], "gh api -X POST")
        self.assertEqual(d["models"]["quoted key"], {"a": 1, "b": {"c": "x"}})
        self.assertEqual(d["models"]["dotted"], {"key": True})
        self.assertEqual(d["models"]["text"], "line1\nline2")
        self.assertEqual(d["models"]["lit"], "C:\\raw\\path")

    def test_matches_tomllib_when_available(self):
        try:
            import tomllib  # type: ignore[import-not-found]
        except ModuleNotFoundError:
            self.skipTest("tomllib not available")
        self.assertEqual(T.loads(PROFILE), tomllib.loads(PROFILE))

    def test_multiline_basic_edge_quotes(self):
        self.assertEqual(T.loads('a = """x""""')["a"], 'x"')
        self.assertEqual(T.loads('a = """one \\\n    two"""')["a"], "one two")

    def test_errors(self):
        bad = [
            "a = ",                      # missing value
            "a = 1\na = 2",              # duplicate key
            "[t]\n[t]",                  # table twice
            'a = "open',                 # unterminated
            "a = [1, 2",                 # unterminated array
            "a = 1 b = 2",               # junk after value
            "a = 1979-05-27",            # dates unsupported
            'a = "\\q"',                 # bad escape
            "= 1",                       # no key
            "a = 1\n[a]",                # key used as table
        ]
        for text in bad:
            with self.subTest(text=text):
                with self.assertRaises(T.TOMLDecodeError):
                    T.loads(text)

    def test_error_is_value_error_with_line(self):
        with self.assertRaises(ValueError) as cm:
            T.loads("a = 1\nb = ")
        self.assertIn("line 2", str(cm.exception))

    def test_empty(self):
        self.assertEqual(T.loads(""), {})
        self.assertEqual(T.loads("# only a comment\n\n"), {})


if __name__ == "__main__":
    unittest.main()
