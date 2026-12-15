"""Tests for hq.py. Run: python3 -m unittest (or pytest) in this folder. No network: gh is mocked."""
from __future__ import annotations

import contextlib
import datetime as dt
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("agent_hq_hq", HERE / "hq.py")
hq = importlib.util.module_from_spec(_spec)
sys.modules["agent_hq_hq"] = hq
_spec.loader.exec_module(hq)  # type: ignore[union-attr]

PROFILE = """
[project]
name = "Example"
owner = "Alex"

[work]
root = "notes/work"

[github]
org = "example-org"

[[repos]]
key = "web"
path = "web"
github = "example-org/web"
stack = "nextjs"

[[repos]]
key = "api"
path = "api"
"""


def git_env(tmp: Path) -> dict:
    cfg = tmp / "gitconfig"
    cfg.write_text("[init]\n\tdefaultBranch = main\n[commit]\n\tgpgsign = false\n")
    return {"GIT_CONFIG_GLOBAL": str(cfg), "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}


def sh(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


class ParsingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.prof = hq.P.Profile.from_dict(
            {"project": {"name": "x", "owner": "Alex"}, "work": {"root": "w"}, "github": {"org": "example-org"},
             "repos": [{"key": "web", "path": "web", "github": "example-org/web"}, {"key": "api", "path": "api"}]},
            Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def test_parse_entry_tags(self):
        e = hq.parse_entry("- 2026-11-24 14:50 B-091 [stage=reviewer blockers=2 min=12.5 sid=ab12cd34] round 1")
        self.assertEqual((e.tid, e.stage, e.blockers, e.minutes, e.text),
                         ("B-091", "reviewer", 2, 12.5, "round 1"))
        plain = hq.parse_entry("- 2026-11-24 14:50 B-091 plain text with 3 blockers (5 min)")
        self.assertEqual((plain.stage, plain.blockers, plain.minutes), (None, 0, None))
        self.assertIsNone(hq.parse_entry("random line"))

    def test_format_tags(self):
        self.assertEqual(hq.format_tags("gates", 1, 4.0, None), "[stage=gates blockers=1 min=4] ")
        self.assertEqual(hq.format_tags(None, None, None, None), "")
        self.assertEqual(hq.format_tags(None, None, 2.5, "abcd1234"), "[min=2.5 sid=abcd1234] ")

    def test_stage_stats_from_tags_only(self):
        lines = [
            "- 2026-11-24 10:00 B-001 [stage=gates blockers=1 min=3] red",
            "- 2026-11-24 10:10 B-001 [stage=reviewer blockers=2] round 1",
            "- 2026-11-24 10:20 B-001 [stage=reviewer blockers=0] approve",
            "- 2026-11-24 10:30 B-001 [stage=panel blockers=4]",
            "- 2026-11-24 10:40 B-001 [stage=ui-verifier blockers=1]",
            "- 2026-11-24 10:50 B-001 [stage=bot blockers=0]",
            "- 2026-11-24 11:00 B-001 [stage=owner blockers=1] owner feedback",
            "- 2026-11-24 11:10 B-001 Review r3 with 7 Blocker and Gates red (free text never counts)",
        ]
        s = hq.stage_stats([hq.parse_entry(l) for l in lines])
        self.assertEqual(s["gates"], {"blockers": 1, "rounds": 1})
        self.assertEqual(s["reviewer"], {"blockers": 2, "rounds": 2})
        self.assertEqual(s["panel"], {"blockers": 4, "rounds": 1})
        self.assertEqual(s["ui-verifier"], {"blockers": 1, "rounds": 1})
        self.assertEqual(s["bot"], {"blockers": 0, "rounds": 1})
        self.assertEqual(s["owner"], {"blockers": 1, "rounds": 1})
        self.assertEqual(s["post-merge"], {"blockers": 0, "rounds": 0})

    def test_agent_minutes_and_format(self):
        es = [hq.parse_entry(l) for l in ["- 2026-01-01 10:00 B-001 [min=24]", "- 2026-01-01 10:00 B-001 [min=3.7]",
                                           "- 2026-01-01 10:00 B-001 (5 min) free text"]]
        self.assertAlmostEqual(hq.agent_minutes(es), 27.7)
        self.assertIsNone(hq.agent_minutes(es[2:]))
        self.assertEqual(hq.fmt_minutes(125), "2h 5m")
        self.assertEqual(hq.fmt_minutes(None), "—")

    def test_parse_pr(self):
        self.assertEqual(hq.parse_pr("web#7087", self.prof), ("example-org/web", 7087))
        self.assertEqual(hq.parse_pr("WEB#1", self.prof), ("example-org/web", 1))
        self.assertEqual(hq.parse_pr("other#5", self.prof), ("example-org/other", 5))  # org fallback
        self.assertEqual(hq.parse_pr("o/r#1", self.prof), ("o/r", 1))
        self.assertEqual(hq.parse_pr("https://github.com/o/r/pull/9", self.prof), ("o/r", 9))
        with self.assertRaises(hq.HQError):
            hq.parse_pr("7087", self.prof)
        with self.assertRaises(hq.HQError):
            hq.parse_pr("api#3", self.prof)  # repo without github
        no_org = hq.P.Profile.defaults(Path(self.tmp.name))
        with self.assertRaises(hq.HQError):
            hq.parse_pr("other#5", no_org)

    def test_file_kind(self):
        cases = {
            "src/a/Foo.test.tsx": "test", "src/a/foo.spec.ts": "test", "tests/unit/x.ts": "test",
            "cypress/e2e/a.cy.ts": "test", "src/__tests__/a.js": "test", "e2e/login.ts": "test",
            "app/test/test_x.py": "test", "pkg/x_test.py": "test", "tests/conftest.py": "test",
            "test_root.py": "test", "docs/guide.md": "docs", "specs/private.md": "docs", "README.md": "docs",
            "src/entities/file/index.ts": "prod", "app/models/latest.py": "prod", "src/contest.ts": "prod",
            "src/attestation.py": "prod",
        }
        for path, kind in cases.items():
            self.assertEqual(hq.file_kind(path), kind, path)

    def test_line_split(self):
        out = hq.line_split([{"filename": "src/a.ts", "additions": 3, "deletions": 1},
                             {"filename": "src/a.test.ts", "additions": 10, "deletions": 0}])
        self.assertEqual(out["prod"], {"files": 1, "add": 3, "del": 1})
        self.assertEqual(out["test"], {"files": 1, "add": 10, "del": 0})

    def test_failure_title(self):
        self.assertTrue(hq.FAILURE_TITLE_RE.search("fix(chat): composer overflow"))
        self.assertTrue(hq.FAILURE_TITLE_RE.search('Revert "feat: x"'))
        self.assertFalse(hq.FAILURE_TITLE_RE.search("feat: prefix fixture"))


class CliTestCase(unittest.TestCase):
    """A project with a profile, a work root and both teams in a temp dir."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.proj = Path(self.tmp.name).resolve()
        (self.proj / ".agent-hq").mkdir()
        self.profile_path = self.proj / ".agent-hq" / "profile.toml"
        self.profile_path.write_text(PROFILE)
        self.root = self.proj / "notes" / "work"
        t = self.root / "build"
        (t / "topics" / "B-100-foo").mkdir(parents=True)
        (t / "archive").mkdir()
        (t / "inbox").mkdir()
        (t / "topics" / "B-100-foo" / "status.md").write_text("---\nid: B-100\ntitle: Foo\ncolumn: In Progress\n---\n")
        (t / "timelog.md").write_text("# Timelog — build\n\n| Date | ID | Phase | Result |\n|---|---|---|---|\n"
                                      "- 2026-11-24 10:00 B-091 x")
        (t / "archive" / "B-091-composer.md").write_text("# B-091\n\n## Timelog\n- x\n")
        (self.root / "office").mkdir()
        self.t = self.root / "build"
        self.clock = mock.patch.object(hq, "now", return_value=dt.datetime(2026, 11, 27, 9, 5))
        self.clock.start()
        self.env = mock.patch.dict(os.environ, {"AGENT_HQ_PROFILE": str(self.profile_path)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.clock.stop()
        self.tmp.cleanup()

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = hq.main(list(args))
        self.out, self.err = out.getvalue(), err.getvalue()
        return rc


class FileCommandTests(CliTestCase):
    def test_log_to_topic_and_archive_note_with_tags(self):
        self.assertEqual(self.run_cli("log", "build", "B-100", "WP", "done", "--stage", "gates",
                                      "--blockers", "1", "--minutes", "4"), 0)
        self.assertEqual((self.t / "topics/B-100-foo/timelog.md").read_text(),
                         "# Timelog — B-100-foo\n\n- 2026-11-27 09:05 B-100 [stage=gates blockers=1 min=4] WP done\n")
        self.run_cli("log", "build", "B-091", "addendum", "--sid", "0123abcd-ef")
        self.run_cli("log", "build", "B-091", "more")
        self.assertTrue((self.t / "archive/B-091-composer.md").read_text().endswith(
            "\n\n## Log\n- 2026-11-27 09:05 B-091 [sid=0123abcd-ef] addendum\n- 2026-11-27 09:05 B-091 more\n"))
        self.assertEqual(self.run_cli("log", "build", "B-555", "x"), 1)

    def test_log_validates(self):
        self.assertEqual(self.run_cli("log", "build", "B-100", "x", "--stage", "lint"), 1)
        self.assertIn("unknown stage", self.err)
        self.assertEqual(self.run_cli("log", "build", "B-100", "x", "--blockers", "-1"), 1)
        self.assertEqual(self.run_cli("log", "build", "B-100", "x", "--sid", "not a uuid!"), 1)

    def test_unknown_team(self):
        self.assertEqual(self.run_cli("list", "nope"), 1)
        self.assertIn("unknown team", self.err)

    def test_root_override_without_profile(self):
        del os.environ["AGENT_HQ_PROFILE"]
        cwd = os.getcwd()
        os.chdir("/")
        try:
            self.assertEqual(self.run_cli("--root", str(self.root), "list", "build"), 0)
            self.assertIn("[B-100] foo", self.out)
            self.assertEqual(self.run_cli("list", "build"), 1)
            self.assertIn("no .agent-hq/profile.toml", self.err)
            self.assertEqual(self.run_cli("--root", str(self.root), "profile"), 1)
        finally:
            os.chdir(cwd)

    def test_profile_discovered_by_walking_up(self):
        del os.environ["AGENT_HQ_PROFILE"]
        cwd = os.getcwd()
        os.chdir(self.t)
        try:
            self.assertEqual(self.run_cli("list", "build"), 0)
            self.assertIn("[B-100] foo", self.out)
        finally:
            os.chdir(cwd)

    def test_invalid_profile_is_reported(self):
        self.profile_path.write_text("[project]\nname = 'x'\n")
        self.assertEqual(self.run_cli("views"), 1)
        self.assertIn("missing required key [project] owner", self.err)

    def test_profile_command(self):
        self.assertEqual(self.run_cli("profile"), 0)
        self.assertIn("owner:          Alex", self.out)
        self.assertIn("repo web", self.out)
        self.assertIn("stack nextjs · skills stack-typescript:typescript, stack-react:react, stack-nextjs:nextjs",
                      self.out)
        self.assertIn("skills — (gates in learnings.md)", self.out)
        self.assertEqual(self.run_cli("profile", "--json"), 0)
        data = json.loads(self.out)
        self.assertEqual(data["project"]["owner"], "Alex")
        self.assertEqual(data["_resolved"]["work_root"], str(self.root))
        self.assertEqual(data["repos"][1]["stack"], "other")
        self.assertEqual(data["repos"][0]["stack_skills"],
                         ["stack-typescript:typescript", "stack-react:react", "stack-nextjs:nextjs"])
        self.assertEqual(data["repos"][0]["stack_skill"], "stack-nextjs:nextjs")
        self.assertEqual(data["repos"][1]["stack_skills"], [])
        self.assertIsNone(data["repos"][1]["stack_skill"])
        self.run_cli("--root", "/elsewhere", "profile", "--json")
        self.assertEqual(json.loads(self.out)["_resolved"]["work_root"], str(Path("/elsewhere").resolve()))


class MetricsTests(CliTestCase):
    PR = {"title": "feat: x", "created_at": "2026-11-20T10:00:00Z", "merged_at": "2026-11-21T12:00:00Z",
          "state": "closed", "additions": 30, "deletions": 5, "changed_files": 3}
    FILES = [{"filename": "src/a.ts", "additions": 10, "deletions": 2},
             {"filename": "src/a.test.ts", "additions": 15, "deletions": 0},
             {"filename": "docs/a.md", "additions": 5, "deletions": 3}]
    LATER = [{"number": 7100, "title": "fix: a crash", "mergedAt": "2026-11-23T10:00:00Z",
              "files": [{"path": "src/a.ts"}]},
             {"number": 7101, "title": "feat: unrelated", "mergedAt": "2026-11-23T10:00:00Z",
              "files": [{"path": "src/a.ts"}]}]

    def fake_gh(self, args):
        self.gh_calls.append(args)
        if args[0] == "api" and args[-1].endswith("/files?per_page=100"):
            return self.FILES
        if args[0] == "api":
            return self.PR
        if args[:2] == ["pr", "list"]:
            return self.LATER
        raise AssertionError(args)

    def setUp(self):
        super().setUp()
        self.gh_calls = []
        self.gh = mock.patch.object(hq, "gh_json", side_effect=self.fake_gh)
        self.gh.start()
        td = self.t / "topics" / "B-100-foo"
        (td / "timelog.md").write_text(
            "# Timelog\n\n"
            "- 2026-11-20 09:00 B-100 [stage=gates blockers=1 min=5] gates red\n"
            "- 2026-11-20 10:00 B-100 [stage=reviewer blockers=2 min=10] round 1\n"
            "- 2026-11-20 11:00 B-100 [stage=reviewer blockers=0] approve\n"
            "- 2026-11-20 12:00 B-100 [stage=bot blockers=1]\n"
            "- 2026-11-20 13:00 B-100 7 Blocker in free text are ignored\n")

    def tearDown(self):
        self.gh.stop()
        super().tearDown()

    def test_metrics_with_key_pr(self):
        self.assertEqual(self.run_cli("metrics", "build", "B-100", "--pr", "web#7087"), 0)
        out = self.out
        self.assertIn("## Metrics B-100", out)
        self.assertIn("(5 entries, 4 with a stage tag)", out)
        self.assertIn("| gates | 1 | 1 |", out)
        self.assertIn("| reviewer | 2 | 2 |", out)
        self.assertIn("| bot | 1 | 1 |", out)
        self.assertIn("- Blockers total: 4 · review rounds (reviewer+panel+ui-verifier+bot): 3", out)
        self.assertIn("- Agent time from `min=` tags: 15m", out)
        self.assertIn("[example-org/web#7087](https://github.com/example-org/web/pull/7087)", out)
        self.assertIn("- PR created -> merged: 26.0 h", out)
        self.assertIn("  - Prod: +10/-2 (1 files)", out)
        self.assertIn("  - Test: +15/-0 (1 files)", out)
        self.assertIn("  - Test:prod (additions) = 1.50", out)
        self.assertIn("1 hit(s)", out)
        self.assertIn("#7100 fix: a crash (1 files: src/a.ts)", out)
        self.assertNotIn("#7101", out)
        self.assertEqual(self.gh_calls[0], ["api", "repos/example-org/web/pulls/7087"])

    def test_metrics_pr_from_the_topic_and_write_archive(self):
        self.run_cli("set", "B-100", "--pr", "web#1", "--pr", "web#2")
        self.run_cli("metrics", "build", "B-100")
        self.assertEqual(self.gh_calls.pop(0), ["api", "repos/example-org/web/pulls/2"])
        self.gh_calls.clear()
        note = self.t / "archive" / "B-091-composer.md"
        note.write_text('---\nprs: ["web#7087"]\n---\n' + note.read_text())
        self.assertEqual(self.run_cli("metrics", "build", "B-091", "--write"), 0)
        self.assertEqual(self.gh_calls[0], ["api", "repos/example-org/web/pulls/7087"])
        arch = (self.t / "archive" / "B-091-composer.md").read_text()
        self.assertIn("## Metrics B-091", arch)
        self.assertIn("## Timelog", arch)
        self.run_cli("metrics", "build", "B-091", "--write")
        self.assertEqual((self.t / "archive" / "B-091-composer.md").read_text().count("## Metrics"), 1)

    def test_metrics_write_topic(self):
        self.assertEqual(self.run_cli("metrics", "build", "B-100", "--pr", "o/r#1", "--write"), 0)
        self.assertIn("## Metrics B-100", (self.t / "topics" / "B-100-foo" / "metrics.md").read_text())

    def test_metrics_without_pr_and_gh_failure(self):
        self.run_cli("metrics", "build", "B-100")
        self.assertIn("- PR: none given and none in the topic", self.out)
        self.gh.stop()
        with mock.patch.object(hq, "gh_json", side_effect=hq.HQError("gh CLI not found")):
            self.run_cli("metrics", "build", "B-100", "--pr", "web#1")
        self.gh.start()
        self.assertIn("- PR metrics unavailable: gh CLI not found", self.out)

    def test_write_metrics_needs_topic_or_archive(self):
        ctx = hq.make_ctx(None, None)
        with self.assertRaises(hq.HQError):
            hq.write_metrics(ctx, "build", "B-999", "## Metrics\n")


class GitTestCase(CliTestCase):
    def setUp(self):
        super().setUp()
        self.genv = mock.patch.dict(os.environ, git_env(Path(self.tmp.name)))
        self.genv.start()

    def tearDown(self):
        self.genv.stop()
        super().tearDown()


class CommitTests(GitTestCase):
    def setUp(self):
        super().setUp()
        sh(self.proj, "init", "-q")
        (self.proj / "product.txt").write_text("v1\n")
        sh(self.proj, "add", "product.txt")
        sh(self.proj, "commit", "-qm", "init")

    def committed_files(self) -> list:
        return sorted(sh(self.proj, "show", "--name-only", "--format=", "HEAD").split())

    def test_commits_only_work_root_changes(self):
        (self.proj / "product.txt").write_text("v2\n")         # outside work root: must stay out
        (self.proj / "staged.txt").write_text("other session\n")
        sh(self.proj, "add", "staged.txt")                       # staged by someone else: must stay out
        self.assertEqual(self.run_cli("commit", "hq: state"), 0)
        self.assertIn("committed", self.out)
        files = self.committed_files()
        self.assertIn("notes/work/build/topics/B-100-foo/status.md", files)
        self.assertNotIn("product.txt", files)
        self.assertNotIn("staged.txt", files)
        self.assertEqual(sh(self.proj, "log", "-1", "--format=%s").strip(), "hq: state")
        status = sh(self.proj, "status", "--porcelain")
        self.assertIn(" M product.txt", status)
        self.assertIn("A  staged.txt", status)

    def test_commits_only_given_paths(self):
        sh(self.proj, "add", "-A")
        sh(self.proj, "commit", "-qm", "baseline")
        (self.t / "archive" / "B-091-composer.md").write_text("new\n")
        (self.t / "timelog.md").write_text("changed\n")
        (self.t / "topics" / "B-100-foo" / "new.md").write_text("n\n")
        self.assertEqual(self.run_cli("commit", "hq: two", "build/archive/B-091-composer.md", str(self.t / "topics")), 0)
        self.assertEqual(self.committed_files(),
                         ["notes/work/build/archive/B-091-composer.md", "notes/work/build/topics/B-100-foo/new.md"])
        self.assertIn("notes/work/build/timelog.md", sh(self.proj, "status", "--porcelain"))

    def test_deleted_file_is_committed(self):
        sh(self.proj, "add", "-A")
        sh(self.proj, "commit", "-qm", "baseline")
        (self.t / "archive" / "B-091-composer.md").unlink()
        self.assertEqual(self.run_cli("commit", "hq: rm", "build/archive/B-091-composer.md"), 0)
        self.assertEqual(self.committed_files(), ["notes/work/build/archive/B-091-composer.md"])
        self.assertEqual(sh(self.proj, "status", "--porcelain"), "")

    def test_rejects_paths_outside_work_root(self):
        self.assertEqual(self.run_cli("commit", "x", str(self.proj / "product.txt")), 1)
        self.assertIn("outside the work root", self.err)
        self.assertEqual(self.run_cli("commit", "x", "../../product.txt"), 1)

    def test_views_leave_git_with_the_next_commit(self):
        views = ["notes/work/Desk.md", "notes/work/build/board.md", "notes/work/build/resume.md"]
        self.profile_path.write_text(PROFILE.replace('root = "notes/work"', 'root = "notes/work"\ngit = false'))
        self.run_cli("views")  # no .gitignore yet, so git tracks them
        self.profile_path.write_text(PROFILE)
        sh(self.proj, "add", "-A")
        sh(self.proj, "commit", "-qm", "before 0.5")
        self.assertIn(views[1], sh(self.proj, "ls-files"))
        self.run_cli("set", "B-100", "--next", "x")
        self.assertEqual(self.run_cli("commit", "hq: state", "build/topics"), 0, self.err)
        tracked = sh(self.proj, "ls-files").split()
        for v in views:
            self.assertNotIn(v, tracked)
            self.assertTrue((self.proj / v).is_file())
        self.run_cli("commit", "hq: rest")
        self.assertEqual(sh(self.proj, "status", "--porcelain"), "")

    def test_waits_for_the_index_lock(self):
        lock = self.proj / ".git" / "index.lock"
        lock.write_text("")
        with mock.patch.object(hq.time, "sleep", side_effect=lambda _: lock.unlink(missing_ok=True)):
            self.assertEqual(self.run_cli("commit", "hq: state"), 0, self.err)
        lock.write_text("")
        (self.t / "x.md").write_text("x")
        with mock.patch.object(hq.time, "sleep"):
            self.assertEqual(self.run_cli("commit", "hq: state"), 1)
        self.assertIn("index.lock", self.err)
        lock.unlink()

    def test_nothing_to_commit(self):
        sh(self.proj, "add", "-A")
        sh(self.proj, "commit", "-qm", "baseline")
        self.assertEqual(self.run_cli("commit", "x"), 0)
        self.assertEqual(self.out.strip(), "nothing to commit")

    def test_skips_when_git_disabled(self):
        self.profile_path.write_text(PROFILE.replace('root = "notes/work"', 'root = "notes/work"\ngit = false'))
        head = sh(self.proj, "rev-parse", "HEAD")
        self.assertEqual(self.run_cli("commit", "x"), 0)
        self.assertIn("skipped: [work] git is false", self.out)
        self.assertEqual(sh(self.proj, "rev-parse", "HEAD"), head)

    def test_rejects_empty_message(self):
        self.assertEqual(self.run_cli("commit", "  "), 1)


class CommitOutsideRepoTests(GitTestCase):
    def test_skips_outside_git_repo(self):
        self.assertEqual(self.run_cli("commit", "x"), 0)
        self.assertIn("not inside a git repository", self.out)


class IdcheckTests(GitTestCase):
    def setUp(self):
        super().setUp()
        self.repo = self.proj / "web"
        self.repo.mkdir()
        sh(self.repo, "init", "-q")
        (self.repo / "a.ts").write_text("export const a = 1 // B-001 legacy context line\n")
        sh(self.repo, "add", "-A")
        sh(self.repo, "commit", "-qm", "init")
        sh(self.repo, "checkout", "-qb", "feature")

    def commit(self, name: str, text: str, msg: str):
        (self.repo / name).write_text(text)
        sh(self.repo, "add", "-A")
        sh(self.repo, "commit", "-qm", msg)

    def test_clean(self):
        self.commit("b.ts", "export const b = 2\n", "feat: add b")
        self.assertEqual(self.run_cli("idcheck", str(self.repo), "main"), 0)
        self.assertIn("idcheck: clean", self.out)

    def test_hits_in_diff_and_message(self):
        self.commit("b.ts", "const x = 1\n// see B-014 and WP-02\nconst y = 2\n", "feat: b\n\nfollows ledger #3")
        self.assertEqual(self.run_cli("idcheck", str(self.repo), "main"), 1)
        self.assertIn("diff b.ts:2: 'B-014'", self.out)
        self.assertIn("diff b.ts:2: 'WP-02'", self.out)
        self.assertRegex(self.out, r"commit [0-9a-f]+: 'ledger #'")
        self.assertNotIn("B-001", self.out)  # only added lines count
        self.assertIn("3 leaked", self.out)

    def test_repo_key_and_errors(self):
        self.commit("b.ts", "// decision round outcome\n", "chore: c")
        self.assertEqual(self.run_cli("idcheck", "web", "main"), 1)
        self.assertIn("'decision round'", self.out)
        self.assertEqual(self.run_cli("idcheck", "nope", "main"), 1)
        self.assertIn("neither a folder nor a [[repos]] key", self.err)
        self.assertEqual(self.run_cli("idcheck", str(self.repo), "no-such-base"), 1)
        self.assertIn("unknown base", self.err)
        self.assertEqual(self.run_cli("idcheck", str(self.root), "main"), 1)


DOCTOR_PROFILE = """
[project]
name = "Example"
owner = "Alex"

[work]
root = "notes/work"

[[repos]]
key = "web"
path = "web"
stack = "nextjs"

[[repos]]
key = "api"
path = "api"
stack = "go"
"""


class DoctorTests(GitTestCase):
    """Fake HOME, fake `gh` on a private PATH, local git repos; no network."""

    def setUp(self):
        super().setUp()
        tmp = Path(self.tmp.name).resolve()
        self.profile_path.write_text(DOCTOR_PROFILE)
        self.run_cli("views")
        self.home = tmp / "home"
        self.home.mkdir()
        self.bin = tmp / "bin"
        self.bin.mkdir()
        os.symlink(shutil.which("git"), self.bin / "git")
        self.set_gh(0)
        self.denv = mock.patch.dict(os.environ, {"HOME": str(self.home), "PATH": str(self.bin)})
        self.denv.start()
        os.environ.pop(hq.ENV_PLUGIN_DIRS, None)
        self.set_git_user()
        # project root is a git repo that ignores the worktree dir
        sh(self.proj, "init", "-q")
        (self.proj / ".gitignore").write_text(".worktrees/\n")
        for key in ("web", "api"):
            repo = self.proj / key
            repo.mkdir()
            sh(repo, "init", "-q")
            (repo / "a.txt").write_text("x\n")
            sh(repo, "add", "-A")
            sh(repo, "commit", "-qm", "init")
        # api: project-local stack skill; web: built-in pack from a plugin dir
        skill = self.proj / ".claude" / "skills" / "stack-go" / "SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("---\nname: stack-go\n---\n")
        self.plugins = tmp / "plugins"
        for name in ("typescript", "react", "nextjs"):
            self.make_plugin(self.plugins / f"stack-{name}", f"stack-{name}", name)
        os.environ[hq.ENV_PLUGIN_DIRS] = str(self.plugins)

    def tearDown(self):
        self.denv.stop()
        super().tearDown()

    def set_gh(self, rc: int):
        gh = self.bin / "gh"
        gh.write_text(f"#!/bin/sh\nexit {rc}\n")
        gh.chmod(0o755)

    def set_git_user(self, user: bool = True):
        cfg = Path(os.environ["GIT_CONFIG_GLOBAL"])
        text = "[init]\n\tdefaultBranch = main\n[commit]\n\tgpgsign = false\n"
        if user:
            text += "[user]\n\tname = t\n\temail = t@example.com\n"
        cfg.write_text(text)

    @staticmethod
    def make_plugin(d: Path, name: str, skill: str):
        (d / ".claude-plugin").mkdir(parents=True)
        (d / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": name}))
        (d / "skills" / skill).mkdir(parents=True)
        (d / "skills" / skill / "SKILL.md").write_text("x")

    def line(self, needle: str) -> str:
        hits = [ln for ln in self.out.splitlines() if needle in ln]
        self.assertTrue(hits, f"no line with {needle!r} in:\n{self.out}")
        return hits[0]

    def assertMark(self, needle: str, mark: str):
        self.assertTrue(self.line(needle).startswith(mark + " "), self.line(needle))

    def test_gates_and_loop_graph(self):
        self.run_cli("doctor")
        self.assertMark("repo web: no [[gates]]", hq.WARN)
        self.profile_path.write_text(DOCTOR_PROFILE + '\n[[gates]]\nname = "lint"\nrepo = "web"\nrun = "true"\n'
                                     '[loop]\nenforce = "off"\n[review]\nextra_gates = ["x"]\n')
        (self.proj / ".agent-hq" / "loop.toml").write_text('[nodes.implement]\nnext = ["pr"]\n')
        self.assertEqual(self.run_cli("doctor"), 1, self.out)
        self.assertMark("repo web: gates lint", hq.OK)
        self.assertMark("repo api: no [[gates]]", hq.WARN)
        self.assertMark("extra_gates is run by hand", hq.WARN)
        self.assertMark("do not stop a push", hq.WARN)
        self.assertMark("without a gate step", hq.FAIL)
        self.assertEqual(self.run_cli("profile"), 0, self.out)
        self.assertIn("lint [web] · enforce off", self.out)

    def test_all_ok(self):
        self.profile_path.write_text(DOCTOR_PROFILE + '\n[[gates]]\nname = "lint"\nrun = "true"\n')
        self.assertEqual(self.run_cli("doctor"), 0, self.out)
        self.assertNotIn(hq.FAIL, self.out)
        self.assertNotIn("\n! ", "\n" + self.out)
        self.assertIn("doctor: 0 error(s), 0 warning(s)", self.out)
        self.assertMark("profile ", hq.OK)
        self.assertMark("work root", hq.OK)
        for skill in ("stack-typescript:typescript", "stack-react:react", "stack-nextjs:nextjs"):
            self.assertMark(f"repo web: stack nextjs → {skill}", hq.OK)
        self.assertMark("repo api: stack go → stack-go", hq.OK)
        self.assertMark("gh CLI authenticated", hq.OK)
        self.assertMark("git user configured", hq.OK)
        self.assertMark("is git-ignored", hq.OK)

    def test_no_profile(self):
        os.environ.pop("AGENT_HQ_PROFILE")
        with tempfile.TemporaryDirectory() as empty, mock.patch.object(os, "getcwd", return_value=empty):
            self.assertEqual(self.run_cli("doctor"), 1)
        self.assertMark("no .agent-hq/profile.toml", hq.FAIL)
        self.assertIn("gh CLI", self.out)  # tool checks still run

    def test_invalid_profile(self):
        self.profile_path.write_text("[project]\nname = 'x'\n")
        self.assertEqual(self.run_cli("doctor"), 1)
        self.assertMark("profile invalid", hq.FAIL)

    def test_work_root_problems(self):
        (self.root / "Desk.md").unlink()
        self.assertEqual(self.run_cli("doctor"), 0)
        self.assertMark("Desk.md missing — hq.py views", hq.WARN)
        (self.t / "topics" / "B-101-bare").mkdir()
        (self.t / "topics" / "B-100-foo" / "status.md").write_text("---\ncolumn: Nope\n---\n")
        (self.t / "topics" / "B-091-other").mkdir()
        self.run_cli("doctor")
        self.assertMark("B-101-bare: has no status.md", hq.WARN)
        self.assertMark("B-100-foo: unknown column 'Nope'", hq.WARN)
        self.assertMark("ID B-091 is used for different topics (composer, other)", hq.WARN)
        (self.t / "board.md").write_text("# Board\n\n## Review\n- [B-090] old — line\n")
        self.assertEqual(self.run_cli("doctor"), 1)
        self.assertMark("build/board.md from before 0.5 — hq.py migrate", hq.FAIL)
        shutil.rmtree(self.root / "office")
        self.assertEqual(self.run_cli("doctor"), 1)
        self.assertMark("missing office/", hq.FAIL)
        self.assertEqual(self.run_cli("--root", str(self.proj / "nowhere"), "doctor"), 1)
        self.assertIn("missing", self.line("work root"))

    def test_repo_path_git_and_base(self):
        shutil.rmtree(self.proj / "web" / ".git")
        shutil.rmtree(self.proj / ".git")
        self.assertEqual(self.run_cli("doctor"), 1)
        self.assertMark("is not inside a git repository", hq.FAIL)
        shutil.rmtree(self.proj / "web")
        self.run_cli("doctor")
        self.assertMark("repo web: path", hq.FAIL)
        self.profile_path.write_text(DOCTOR_PROFILE.replace('stack = "go"', 'stack = "go"\nbase = "develop"'))
        self.run_cli("doctor")
        self.assertMark("base branch 'develop'", hq.FAIL)
        sh(self.proj / "api", "update-ref", "refs/remotes/origin/develop", "HEAD")
        self.run_cli("doctor")
        self.assertMark("repo api: ", hq.OK)

    def test_subprojects_of_one_checkout(self):
        mono = self.proj / "mono"
        for sub in ("apps/web", "services/worker"):
            (mono / sub).mkdir(parents=True)
            (mono / sub / "a.txt").write_text("x\n")
        sh(mono, "init", "-q")
        sh(mono, "add", "-A")
        sh(mono, "commit", "-qm", "init")
        sh(mono, "branch", "develop")
        self.profile_path.write_text(DOCTOR_PROFILE.replace('path = "web"', 'path = "mono/apps/web"').replace(
            'path = "api"', 'path = "mono/services/worker"\nbase = "develop"'))
        self.assertEqual(self.run_cli("doctor"), 0, self.out)
        self.assertMark(f"repo web: {mono / 'apps' / 'web'} (subproject of {mono}) (base main)", hq.OK)
        self.assertMark(f"repo api: {mono / 'services' / 'worker'} (subproject of {mono}) (base develop)", hq.OK)
        self.assertEqual(self.run_cli("profile"), 0)
        self.assertIn(f"subproject apps/web of {mono}", self.line("repo web"))
        self.run_cli("profile", "--json")
        repos = json.loads(self.out)["repos"]
        self.assertEqual([r["git_root"] for r in repos], [str(mono), str(mono)])
        self.assertEqual([r["git_subdir"] for r in repos], ["apps/web", "services/worker"])
        # base branch is checked in the checkout the subproject belongs to
        self.profile_path.write_text(DOCTOR_PROFILE.replace('path = "web"', 'path = "mono/apps/web"\nbase = "nope"'))
        self.assertEqual(self.run_cli("doctor"), 1)
        self.assertMark("repo web: ", hq.FAIL)
        self.assertIn("(subproject of", self.line("base branch 'nope'"))

    def test_repo_outside_any_git_repo_fails(self):
        shutil.rmtree(self.proj / ".git")
        (self.proj / "plain").mkdir()
        self.profile_path.write_text(DOCTOR_PROFILE.replace('path = "web"', 'path = "plain"'))
        self.assertEqual(self.run_cli("doctor"), 1)
        self.assertMark(f"repo web: {self.proj / 'plain'} is not inside a git repository", hq.FAIL)
        self.run_cli("profile")
        self.assertIn("not in a git repo", self.line("repo web"))

    def test_local_stack_skill_missing(self):
        shutil.rmtree(self.proj / ".claude")
        self.assertEqual(self.run_cli("doctor"), 1)
        self.assertMark("repo api: stack go", hq.FAIL)
        self.assertIn("/agent-hq:new-stack go api", self.line("repo api: stack go"))

    def test_user_level_skill_counts(self):
        shutil.rmtree(self.proj / ".claude")
        f = self.home / ".claude" / "skills" / "stack-go" / "SKILL.md"
        f.parent.mkdir(parents=True)
        f.write_text("x")
        self.assertEqual(self.run_cli("doctor"), 0, self.out)

    def test_plugin_skill_lookup(self):
        os.environ.pop(hq.ENV_PLUGIN_DIRS)
        self.assertEqual(self.run_cli("doctor"), 0)  # a warning only
        self.assertMark("repo web: stack nextjs → stack-typescript", hq.WARN)
        self.assertIn("claude plugin install stack-typescript@agent-hq --scope project",
                      self.line("repo web: stack nextjs → stack-typescript"))
        self.assertIn("claude plugin install stack-nextjs@agent-hq --scope project",
                      self.line("repo web: stack nextjs → stack-nextjs"))
        inst = self.home / ".claude" / "plugins" / "installed_plugins.json"
        inst.parent.mkdir(parents=True)
        entry = {"scope": "project", "projectPath": str(self.proj / "other-project"), "installPath": "/x"}
        inst.write_text(json.dumps({"version": 2, "plugins": {"stack-nextjs@agent-hq": [entry]}}))
        self.run_cli("doctor")
        self.assertMark("repo web: stack nextjs → stack-nextjs", hq.WARN)
        self.assertIn("only for other projects", self.line("repo web: stack nextjs → stack-nextjs"))
        entry["projectPath"] = str(self.proj)
        inst.write_text(json.dumps({"version": 2, "plugins": {"stack-nextjs@agent-hq": [entry]}}))
        self.run_cli("doctor")
        self.assertMark("repo web: stack nextjs → stack-nextjs", hq.OK)
        inst.write_text(json.dumps({"version": 2, "plugins": {"stack-nextjs@agent-hq": [{"scope": "user"}]}}))
        self.run_cli("doctor")
        self.assertMark("repo web: stack nextjs → stack-nextjs", hq.OK)

    def test_explicit_plugin_skill_via_plugin_dir(self):
        self.make_plugin(self.plugins / "my-go", "my-go", "go")
        self.profile_path.write_text(DOCTOR_PROFILE.replace('stack = "go"', 'stack = "go"\nstack_skill = "my-go:go"'))
        shutil.rmtree(self.proj / ".claude")
        self.assertEqual(self.run_cli("doctor"), 0, self.out)
        self.assertMark("repo api: stack go → my-go:go", hq.OK)
        self.profile_path.write_text(DOCTOR_PROFILE.replace('stack = "go"', 'stack = "go"\nstack_skill = "my-go:rust"'))
        self.run_cli("doctor")
        self.assertMark("repo api: stack go → my-go:rust", hq.WARN)
        self.assertIn("my-go@<marketplace>", self.line("repo api: stack"))

    def test_retired_stack_name_fails_with_its_replacement(self):
        self.profile_path.write_text(DOCTOR_PROFILE.replace('stack = "nextjs"', 'stack = "nextjs-pnpm"'))
        self.assertEqual(self.run_cli("doctor"), 1, self.out)
        self.assertMark("stack 'nextjs-pnpm' no longer exists", hq.FAIL)
        self.assertIn('set stack = "nextjs" (loads typescript, react, nextjs)', self.line("no longer exists"))

    def test_stack_list_checks_each_skill(self):
        self.profile_path.write_text(DOCTOR_PROFILE.replace('stack = "go"', 'stack = ["typescript", "go"]'))
        self.assertEqual(self.run_cli("doctor"), 0, self.out)
        self.assertMark("repo api: stack typescript, go → stack-typescript:typescript", hq.OK)
        self.assertMark("repo api: stack typescript, go → stack-go", hq.OK)
        shutil.rmtree(self.proj / ".claude")
        self.assertEqual(self.run_cli("doctor"), 1)
        self.assertMark("repo api: stack typescript, go → stack-go", hq.FAIL)
        self.assertIn("/agent-hq:new-stack go api", self.line("repo api: stack typescript, go → stack-go"))

    def test_stack_other_warns(self):
        self.profile_path.write_text(DOCTOR_PROFILE.replace('stack = "go"', 'stack = "other"'))
        self.assertEqual(self.run_cli("doctor"), 0)
        self.assertMark("repo api: stack other", hq.WARN)
        self.assertIn("learnings.md", self.line("repo api: stack"))

    def test_gh_missing_or_unauthenticated(self):
        self.set_gh(1)
        self.assertEqual(self.run_cli("doctor"), 0)
        self.assertMark("gh auth status failed", hq.WARN)
        (self.bin / "gh").unlink()
        self.run_cli("doctor")
        self.assertMark("gh CLI not on PATH", hq.WARN)

    def test_git_user_missing(self):
        self.set_git_user(False)
        with mock.patch.dict(os.environ, {"GIT_CONFIG_NOSYSTEM": "1"}):
            self.assertEqual(self.run_cli("doctor"), 0)
        self.assertMark("user.name and user.email not configured", hq.WARN)

    def test_work_git_tracked_in_product_repo(self):
        self.assertEqual(self.run_cli("doctor"), 0, self.out)
        self.assertMark(f"work root {self.root} is tracked in the git repository {self.proj}", hq.OK)

    def test_work_git_ignored_work_root_fails(self):
        exclude = self.proj / ".git" / "info" / "exclude"
        exclude.parent.mkdir(parents=True, exist_ok=True)
        exclude.write_text("notes/work/\n")
        self.assertEqual(self.run_cli("doctor"), 1)
        line = self.line("is git-ignored in")
        self.assertTrue(line.startswith(hq.FAIL + " "), line)
        self.assertIn("git init the work root", line)
        self.assertIn("un-ignore it", line)
        # own repo in the work root (still excluded from the product repo): ok
        sh(self.root, "init", "-q", "-b", "main")
        self.assertEqual(self.run_cli("doctor"), 0, self.out)
        self.assertMark(f"work root {self.root} is its own git repository", hq.OK)

    def test_work_git_outside_any_repo_fails(self):
        shutil.rmtree(self.proj / ".git")
        self.assertEqual(self.run_cli("doctor"), 1)
        line = self.line("is not inside a git repository — git init the work root")
        self.assertTrue(line.startswith(hq.FAIL + " "), line)
        self.assertIn("[work] git = false", line)

    def test_work_git_off_is_ok(self):
        self.profile_path.write_text(DOCTOR_PROFILE.replace('root = "notes/work"', 'root = "notes/work"\ngit = false'))
        shutil.rmtree(self.proj / ".git")
        self.run_cli("doctor")
        self.assertMark("work root git commits off", hq.OK)

    def test_worktree_dir_not_ignored(self):
        (self.proj / ".gitignore").write_text("")
        self.assertEqual(self.run_cli("doctor"), 0)
        self.assertMark("is not git-ignored", hq.WARN)
        self.assertIn("add '.worktrees/' to ", self.out)
        self.assertIn("info/exclude (local only, recommended) or to ", self.line("is not git-ignored"))
        self.assertIn(".gitignore (shared)", self.line("is not git-ignored"))
        shutil.rmtree(self.proj / ".git")
        self.run_cli("doctor")
        self.assertMark("project root is not a git repo", hq.OK)


if __name__ == "__main__":
    unittest.main()
