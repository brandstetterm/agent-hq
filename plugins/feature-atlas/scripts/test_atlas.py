"""Tests for atlas.py and _toml.py: temp vault + temp git repos, no network (a fake `gh` stands in for GitHub).

Run: python3 -m unittest discover -s plugins/feature-atlas/scripts -p 'test_*.py'
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ATLAS = HERE / "atlas.py"
sys.path.insert(0, str(HERE))
import _toml  # noqa: E402

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.com", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

PROFILE = """\
[project]
name = "Example"
owner = "Alex"

[work]
root = "kb/work"

[kb]
root = "kb"
atlas_dir = "Product/Feature Atlas"

[[repos]]
key = "web"
path = "web"
github = "example-org/web"
base = "main"

[[repos]]
key = "api"
path = "services/api"
base = "main"
"""


def card(area, title, *, code_paths, commits=None, old_fields="", depends="[]", status="verified", body=""):
    commits_line = f"commits: {commits}\n" if commits else ""
    return (f"---\ntype: feature\narea: \"{area}\"\nstatus: {status}\nmaturity: live\nverified: \"2026-01-01\"\n"
            f"{commits_line}{old_fields}repositories: [web]\nflags: []\nroutes: [/{title.lower().replace(' ', '-')}]\n"
            f"endpoints: []\ndepends_on: {depends}\ncode_paths: {code_paths}\ntags: [feature-atlas]\n---\n\n"
            f"# {title}\n\n> {title} summary sentence.\n\n## How it works\n{body}\n\n## Verification\nchecked.\n")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="atlas-"))
        self.root = self.tmp / "proj"
        (self.root / ".agent-hq").mkdir(parents=True)
        self.profile = self.root / ".agent-hq" / "profile.toml"
        self.profile.write_text(PROFILE)
        self.web = self.make_repo("web", {"src/chat/stream.ts": "a\n", "src/auth/login.ts": "b\n", "README.md": "r\n"})
        self.api = self.make_repo("services/api", {"app/chat.py": "c\n"})
        self.web_sha = self.sha(self.web)
        self.api_sha = self.sha(self.api)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # helpers
    def git(self, repo, *args):
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                           env={**os.environ, **GIT_ENV})
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def make_repo(self, rel, files):
        repo = self.root / rel
        repo.mkdir(parents=True)
        self.git(repo, "init", "-q", "-b", "main")
        for f, t in files.items():
            (repo / f).parent.mkdir(parents=True, exist_ok=True)
            (repo / f).write_text(t)
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-q", "-m", "init")
        return repo

    def sha(self, repo):
        return self.git(repo, "rev-parse", "--short", "HEAD")

    def commit(self, repo, path, text, msg="change"):
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(text)
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-q", "-m", msg)
        return self.git(repo, "rev-parse", "HEAD")

    def run_atlas(self, *args, ok=True, env=None):
        r = subprocess.run([sys.executable, str(ATLAS), "--profile", str(self.profile), *args],
                           capture_output=True, text=True, cwd=str(self.tmp), env={**os.environ, **(env or {})})
        if ok:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    @property
    def vault(self):
        return self.root / "kb"

    @property
    def atlas(self):
        return self.vault / "Product" / "Feature Atlas"


class InitTest(Base):
    def test_scaffold_is_idempotent_and_keeps_existing_files(self):
        (self.atlas).mkdir(parents=True)
        (self.atlas / "Feature Atlas - Findings.md").write_text("mine\n")
        (self.atlas / ".gitignore").write_text("custom\n")
        out = self.run_atlas("init").stdout
        self.assertIn("atlas_dir already set", out)
        self.assertIn("atlas-areas.toml missing", out)
        self.assertEqual((self.atlas / "Feature Atlas - Findings.md").read_text(), "mine\n")
        self.assertTrue((self.atlas / "Feature Atlas.md").exists())
        self.assertFalse((self.vault / "Home.md").exists())  # the vault skeleton is kb-vault's
        ignore = (self.atlas / ".gitignore").read_text()
        self.assertTrue(ignore.startswith("custom\n") and ".index/" in ignore)
        again = self.run_atlas("init").stdout
        self.assertIn("created 0 files", again)
        self.assertEqual((self.atlas / ".gitignore").read_text(), ignore)

    def test_adds_atlas_dir_under_kb_when_missing(self):
        self.profile.write_text(PROFILE.replace('atlas_dir = "Product/Feature Atlas"\n', ""))
        dry = self.run_atlas("init", "--atlas-dir", "Atlas", "--dry-run").stdout
        self.assertIn("would add [kb] atlas_dir = 'Atlas'", dry)
        self.assertNotIn("atlas_dir", self.profile.read_text())
        self.run_atlas("init", "--atlas-dir", "Atlas")
        data = _toml.loads(self.profile.read_text())
        self.assertEqual(data["kb"], {"root": "kb", "atlas_dir": "Atlas"})
        self.assertEqual(len(data["repos"]), 2)
        self.assertTrue((self.vault / "Atlas" / "Feature Atlas.md").exists())
        out = self.run_atlas("init", "--atlas-dir", "Other").stdout  # second run: profile wins
        self.assertIn("ignored, the profile wins", out)
        self.assertEqual(self.profile.read_text().count("atlas_dir"), 1)

    def test_needs_kb_root(self):
        self.profile.write_text(PROFILE.replace('root = "kb"\n', ""))
        r = self.run_atlas("init", ok=False)
        self.assertIn("kb-vault", r.stdout + r.stderr)
        r = self.run_atlas("find", "x", ok=False)
        self.assertIn("kb-vault", r.stdout + r.stderr)


class AtlasTest(Base):
    def setUp(self):
        super().setUp()
        self.run_atlas("init")
        entry = self.atlas / "Feature Atlas.md"
        entry.write_text(entry.read_text().replace("commits: {}", f'commits: {{web: "{self.web_sha}", api: "{self.api_sha}"}}'))
        (self.atlas / "Chat").mkdir()
        (self.atlas / "Auth").mkdir()
        (self.atlas / "Chat" / "Chat Streaming.md").write_text(card(
            "Chat", "Chat Streaming", code_paths='["web:src/chat/", "api:app/chat.py"]',
            commits=f'{{web: "{self.web_sha}", api: "{self.api_sha}"}}',
            depends='["Auth Login", "[Area - Auth](<../Auth/Area - Auth.md>)"]',
            body="Streams tokens `web:src/chat/stream.ts:1`, `api:app/chat.py:1`, `web:src/chat/stream.ts:1`, "
                 "`web:src/chat/stream.ts:1`, `api:app/chat.py:1`."))
        (self.atlas / "Auth" / "Auth Login.md").write_text(card(
            "Auth", "Auth Login", code_paths="\n  - web:src/auth/login.ts\n", old_fields=f'web_commit: "{self.web_sha}"\n'))
        (self.atlas / "Auth" / "Area - Auth.md").write_text("---\ntype: feature-area\narea: \"Auth\"\n---\n# Area - Auth\n")
        (self.vault / "Architecture").mkdir(parents=True)
        (self.vault / "Architecture" / "Streaming overview.md").write_text("# Streaming overview\nstreaming\n")

    def test_find_searches_cards_only(self):
        out = self.run_atlas("find", "streaming").stdout
        self.assertIn("## Feature Atlas cards (1 match", out)
        self.assertIn("Chat Streaming", out)
        self.assertIn("code unchanged", out)
        self.assertNotIn("Streaming overview", out)
        out = self.run_atlas("find", "login", "--area", "chat", "--no-stale").stdout
        self.assertIn("(0 match", out)
        self.assertIn("kb-vault", out)
        self.assertIn("Auth Login", self.run_atlas("find", "login", "--no-stale").stdout)

    def test_owner_accepts_key_folder_and_absolute_paths(self):
        out = self.run_atlas("owner", "web:src/chat/stream.ts", "web/src/auth/login.ts",
                             str(self.api / "app" / "chat.py"), "web/README.md").stdout
        self.assertIn("## web:src/chat/stream.ts  (1 cards)", out)
        self.assertIn("Chat Streaming", out)
        self.assertIn("## web/src/auth/login.ts  (1 cards)", out)
        self.assertIn("Auth Login", out)
        self.assertIn("covers it via api:app/chat.py", out)
        self.assertIn("## web/README.md  (0 cards)", out)

    def test_owner_follows_moved_files(self):
        self.git(self.web, "mv", "src/auth/login.ts", "src/auth/signin.ts")
        self.git(self.web, "commit", "-q", "-m", "rename")
        out = self.run_atlas("owner", "web:src/auth/signin.ts").stdout
        self.assertIn("was web:src/auth/login.ts", out)
        self.assertIn("Auth Login", out)

    def test_deps_both_directions(self):
        out = self.run_atlas("deps", "Chat Streaming").stdout
        self.assertIn("- Auth Login  [Auth]", out)
        self.assertIn("- Area - Auth  (area note)", out)
        self.assertIn("## Used by (0 cards", out)
        out = self.run_atlas("deps", "auth login").stdout
        self.assertIn("## Used by (1 cards", out)
        self.assertIn("- Chat Streaming  [Chat]", out)

    def test_stale_detects_commit_touching_evidence_file(self):
        self.assertIn("code changed 0 · unchanged 2", self.run_atlas("stale").stdout)
        self.commit(self.web, "src/chat/stream.ts", "a2\n")
        out = self.run_atlas("stale").stdout
        self.assertIn("Chat / Chat Streaming", out)
        self.assertIn("web:src/chat/stream.ts", out)
        self.assertNotIn("Auth Login", out)
        self.assertIn("code changed 1 · unchanged 1", out)

    def test_mark_stale_by_files_and_range(self):
        out = self.run_atlas("mark-stale", "--repo", "web", "--files", "web/src/chat/stream.ts", "--dry-run").stdout
        self.assertIn("would be marked stale", out)
        self.assertIn("status: verified", (self.atlas / "Chat" / "Chat Streaming.md").read_text())
        out = self.run_atlas("mark-stale", "--repo", "web", "--files", "src/chat/stream.ts").stdout
        self.assertIn("1 marked stale", out)
        self.assertIn("index rebuilt", out)
        text = (self.atlas / "Chat" / "Chat Streaming.md").read_text()
        self.assertIn("status: stale\nstale_since:", text)
        self.assertIn('stale_reason: "web files changed"', text)
        self.assertIn("already marked", self.run_atlas("mark-stale", "--repo", "web", "--files", "src/chat/stream.ts").stdout)
        marked = self.run_atlas("marked").stdout
        self.assertIn("Chat / Chat Streaming  [stale since", marked)
        self.assertIn("1 cards are not verified", marked)
        idx = json.loads((self.atlas / ".index" / "atlas.json").read_text())
        self.assertEqual({c["title"]: c["status"] for c in idx["cards"]}["Chat Streaming"], "stale")
        new = self.commit(self.web, "src/auth/login.ts", "b2\n")
        out = self.run_atlas("mark-stale", "--repo", "web", "--range", f"{self.web_sha}..{new}").stdout
        self.assertIn("marked Auth Login", out.replace("  ", " "))

    def test_mark_stale_by_pr_uses_gh(self):
        merge = self.commit(self.web, "src/auth/login.ts", "b3\n")
        bindir = self.tmp / "bin"
        bindir.mkdir()
        gh = bindir / "gh"
        payload = {"state": "MERGED", "files": [{"path": "src/auth/login.ts"}], "mergeCommit": {"oid": merge}}
        gh.write_text("#!/bin/sh\n"
                      "if [ \"$3\" = \"7\" ]; then echo '{\"state\": \"OPEN\", \"files\": []}'; exit 0; fi\n"
                      f"echo '{json.dumps(payload)}'\n")
        gh.chmod(0o755)
        env = {"PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}"}
        r = self.run_atlas("mark-stale", "--repo", "web", "--pr", "7", ok=False, env=env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not MERGED", r.stdout + r.stderr)
        out = self.run_atlas("mark-stale", "--repo", "web", "--pr", "12", env=env).stdout
        self.assertIn("Auth Login", out)
        self.assertIn('stale_reason: "web PR #12"', (self.atlas / "Auth" / "Auth Login.md").read_text())
        r = self.run_atlas("mark-stale", "--repo", "api", "--pr", "3", ok=False, env=env)
        self.assertIn("no `github`", r.stdout + r.stderr)

    def test_index_writes_json_and_plain_link_notes(self):
        out = self.run_atlas("index").stdout
        self.assertIn("cards 2 · verified 2 · stale 0 · draft 0 · areas 2", out)
        self.assertIn("broken depends_on: 0", out)
        self.assertIn("low evidence (<5 refs): Auth Login", out)
        idx = json.loads((self.atlas / ".index" / "atlas.json").read_text())
        cards = {c["title"]: c for c in idx["cards"]}
        self.assertEqual(cards["Auth Login"]["commits"], {"web": self.web_sha})  # old per-repo field
        self.assertEqual(cards["Chat Streaming"]["commits"], {"web": self.web_sha, "api": self.api_sha})
        self.assertEqual(cards["Chat Streaming"]["evidence_refs"], 5)
        flat = (self.atlas / "Feature Atlas - All Features.md").read_text()
        self.assertIn("[Chat Streaming](<Chat/Chat Streaming.md>)", flat)
        entry = (self.atlas / "Feature Atlas.md").read_text()
        self.assertIn("| [Auth](<Auth/Area - Auth.md>) | 1 | 1 | 0 | 0 |", entry)
        self.assertIn("| **Total** | **2** |", entry)
        for f in (flat, entry):
            self.assertNotIn("[[", f)
        self.assertIn(".index/", (self.atlas / ".gitignore").read_text())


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
        self.assertEqual(d["kb"]["atlas_dir"], "Product/Feature Atlas")
        self.assertEqual([r["key"] for r in d["repos"]], ["web", "api"])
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
