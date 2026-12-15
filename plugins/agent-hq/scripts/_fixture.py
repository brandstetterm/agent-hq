"""Shared test project: a profile and a product repo with a base branch and one change. Not shipped behaviour."""
import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import gates


def sh(cwd, *args):
    return subprocess.run(args, cwd=str(cwd), check=True, capture_output=True, text=True).stdout.strip()


def commit(wt, msg="change"):
    sh(wt, "git", "add", "-A")
    sh(wt, "git", "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", msg)


def gate(run, name="mine", **kw):
    return "[[gates]]\n" + "".join(f"{k} = {json.dumps(v)}\n" for k, v in {"name": name, "run": run, **kw}.items())


def call(main, *args):
    """(exit code, everything printed)"""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        rc = main([str(a) for a in args])
    return rc, out.getvalue()


class Project(unittest.TestCase):
    """<tmp>/shop with .agent-hq/ and the repo web/; `self.wt` is the team's worktree with one commit on top of main."""

    REPOS = '[[repos]]\nkey = "web"\npath = "web"\ngithub = "acme/web"\n'

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name).resolve() / "shop"
        self.web, self.wt = self.root / "web", self.root / ".worktrees" / "B-900-wp01"
        (self.root / ".agent-hq").mkdir(parents=True)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("AGENT_HQ_", "CLAUDE"))}
        p = mock.patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        self.profile()
        (self.web / "src").mkdir(parents=True)
        sh(self.web, "git", "init", "-q", "-b", "main")
        (self.web / "src" / "old.ts").write_text("1\n")
        commit(self.web, "base")
        sh(self.web, "git", "worktree", "add", "-q", "-b", "feat/x", self.wt)
        (self.wt / "src" / "a b.ts").write_text("1\n")
        (self.wt / "readme.md").write_text("1\n")
        commit(self.wt)
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        os.chdir(self.root)

    def profile(self, *blocks, head=""):
        text = f'[project]\nname = "shop"\nowner = "Alex"\n[work]\nroot = "notes"\n{head}\n{self.REPOS}' + "\n".join(blocks)
        (self.root / ".agent-hq" / "profile.toml").write_text(text, encoding="utf-8")

    @property
    def prof(self):
        return gates.profile_for(self.wt)

    def gates(self, *args):
        return call(gates.main, "run", "--wt", self.wt, *args)
