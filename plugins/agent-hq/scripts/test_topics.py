"""Tests for topics.py, migrate.py and the topic commands of hq.py. Run: python3 -m unittest discover -s scripts"""
import datetime as dt
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hq  # noqa: E402
import loop  # noqa: E402
import topics as T  # noqa: E402
from _fixture import Project, call, gate, sh  # noqa: E402

OLD_BOARD = """# Board

## Backlog
- [B-089] drop-settings — later
## Decision
- [B-007] runs-tab — waiting for decision
## Review (Alex)
- [B-090] stageshow — PR open https://github.com/acme/web/pull/12
- [B-085] mascot — draft PR
## Parked
- [B-060] Some idea without a slug
## Done
- [B-085] mascot — merged
- [B-050] gone — nowhere else
- [B-014] archived — web
"""


class Work(Project):
    def setUp(self):
        super().setUp()
        self.notes = self.root / "notes"
        for team in T.TEAMS:
            for sub in ("topics", "archive", "inbox"):
                (self.notes / team / sub).mkdir(parents=True)
        self.build = self.notes / "build"

    def hq(self, *args, rc=0):
        code, out = call(hq.main, *args)
        self.assertEqual(code, rc, out)
        return out

    def view(self, name):
        return (self.notes / name).read_text(encoding="utf-8")

    def status(self, tid):
        return T.find(self.notes, tid)


class Frontmatter(unittest.TestCase):
    def read(self, text):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        p = Path(t.name) / "n.md"
        p.write_text(text, encoding="utf-8")
        return T.read_meta(p)

    def test_what_is_written_is_read_back(self):
        for v in ('Use ";" or ","?', "Fix #12: a & b", "true", "- x", "[a]", "12", "Ümlaut — ok", "it's", "a\\b", "2026-01-02 10:00"):
            meta, body = self.read(T.merge_meta("", {"k": v, "prs": ["web#1", 'a"b,c']}))
            self.assertEqual((meta["k"], meta["prs"], body), (v, ["web#1", 'a"b,c'], ""))
        self.assertEqual(self.read(T.merge_meta("", {"k": "two\nlines"}))[0]["k"], "two lines")

    def test_forms_an_editor_writes(self):
        meta, body = self.read("---\ntitle: 'it''s'\nprs:\n  - web#1\n  - \"api#2\"\nwaiting: >-\n  long\n  text\nnext:\nempty: []\n---\n\nbody\n")
        self.assertEqual(meta, {"title": "it's", "prs": ["web#1", "api#2"], "waiting": "long text", "next": "", "empty": []})
        self.assertEqual(body.strip(), "body")

    def test_other_keys_and_the_body_stay(self):
        text = "---\ntags:\n  - a\ncolumn: Review\nmine: 'x'\n---\n\n# Note\n\n---\ntext\n"
        out = T.merge_meta(text, {"column": "Done", "new": "n"})
        self.assertEqual(out, "---\ntags:\n  - a\ncolumn: Done\nmine: 'x'\nnew: n\n---\n\n# Note\n\n---\ntext\n")
        self.assertEqual(T.merge_meta(out, {"tags": None, "new": None}), "---\ncolumn: Done\nmine: 'x'\n---\n\n# Note\n\n---\ntext\n")
        with self.assertRaises(T.TopicError):
            T.merge_meta("---\nid: x\n", {"a": "b"})

    def test_columns(self):
        for name, col in (("review", "Review"), ("in-progress", "In Progress"), ("IN_PROGRESS", "In Progress"), ("back", "Backlog")):
            self.assertEqual(T.resolve_column(name), col)
        for bad in ("d", "", "later"):
            with self.assertRaises(T.TopicError):
                T.resolve_column(bad)


class Commands(Work):
    def test_new_set_and_the_views(self):
        self.assertIn("B-001 -> ", self.hq("new", "build", "--slug", "csv-export", "--title", "CSV export"))
        self.assertIn("csv-export — CSV export", self.view("build/board.md").split("## Backlog (1)")[1])
        self.assertIn("1 in the backlog", self.hq("list"))
        self.hq("set", "B-001", "--column", "decision", "--waiting", 'Use ";" or ","?', "--next", "Build it", "--pr", "web#5")
        (self.build / "topics/B-001-csv-export/design.md").write_text("x")
        self.hq("set", "B-001", "--pr", "web#5", "--pr", "web#6")
        self.assertEqual(self.status("B-001").prs, ["web#5", "web#6"])
        desk = self.view("Desk.md")
        self.assertIn("What waits on Alex", desk)
        self.assertIn("## Decision needed (1)", desk)
        self.assertIn('**Use ";" or ","?** · [web#5](https://github.com/acme/web/pull/5)', desk)
        self.assertIn("[design](build/topics/B-001-csv-export/design.md)", desk)
        resume = self.view("build/resume.md")
        self.assertIn('- **Waiting on Alex:** Use ";" or ","?\n- **Next:** Build it', resume)
        out = self.hq("list", "--waiting")
        self.assertIn("waiting: Use", out)
        self.hq("set", "B-001", "--column", "ready", "--waiting", "")
        self.assertIn("## Decision needed (0)", self.view("Desk.md"))
        self.assertIn("(no open topics)", self.hq("list", "--waiting"))

    def test_a_question_puts_a_topic_on_the_desk_in_any_column_once(self):
        self.hq("new", "build", "--slug", "a", "--title", "A", "--column", "review", "--waiting", "Merge?")
        self.hq("new", "office", "--slug", "b", "--title", "B", "--column", "review")
        desk = self.view("Desk.md")
        self.assertIn("## Decision needed (1)", desk)
        self.assertIn("## Review / approval (1)", desk)
        self.assertEqual(desk.count("[B-001]"), 1)

    def test_mistakes_are_named(self):
        self.assertIn("slug", self.hq("new", "build", "--slug", "../x", "--title", "x", rc=1))
        self.assertIn("unknown column", self.hq("new", "build", "--slug", "x", "--title", "x", "--column", "nope", rc=1))
        self.assertIn("cannot parse PR", self.hq("new", "build", "--slug", "x", "--title", "x", "--pr", "nope", rc=1))
        self.assertEqual(list((self.build / "topics").iterdir()), [])
        self.assertIn("no topic folder", self.hq("set", "B-404", "--next", "x", rc=1))
        self.assertIn("not a topic ID", self.hq("set", "X-1", "--next", "x", rc=1))
        self.hq("new", "build", "--slug", "x", "--title", "x")
        self.assertIn("nothing to set", self.hq("set", "B-001", rc=1))

    def test_a_broken_status_file_is_shown_and_repaired(self):
        self.hq("new", "build", "--slug", "x", "--title", "x")
        path = self.status("B-001").path
        path.write_text(path.read_text().replace("column: Backlog", "column: Somewhere"))
        self.hq("views")
        self.assertIn("## Not readable\n\n- B-001-x: unknown column 'Somewhere'", self.view("build/board.md"))
        self.assertIn("unknown column", self.hq("list"))
        self.hq("set", "B-001", "--column", "design")
        self.assertNotIn("Not readable", self.view("build/board.md"))

    def test_one_command_restores_deleted_views(self):
        self.hq("new", "build", "--slug", "x", "--title", "x", "--column", "design")
        before = {v: self.view(v) for v in T.VIEWS}
        for v in T.VIEWS:
            (self.notes / v).unlink()
        self.hq("views")
        self.assertEqual({v: self.view(v) for v in T.VIEWS}, before)

    def test_close_keeps_the_balance_in_the_archive_note(self):
        self.hq("new", "build", "--slug", "x", "--title", "The x", "--pr", "web#5")
        self.assertIn("write it first", self.hq("close", "B-001", "ok", rc=1))
        clock = mock.patch.object(hq, "now", return_value=dt.datetime(2026, 3, 4, 9, 5))
        clock.start()
        self.addCleanup(clock.stop)
        self.hq("log", "build", "B-001", "start", "--minutes", "90")
        note = self.build / "archive/B-001-x.md"
        note.write_text("# The x\n\nText\n\n## Follow-ups\n- [ ] Check after release\n- [x] old\n\n## Other\n- [ ] no\n")
        self.hq("close", "B-001", "Merged: 1 | 2")
        meta, body = T.read_meta(note)
        self.assertEqual((meta["result"], meta["agent"], meta["elapsed"], meta["prs"]), ("Merged: 1 | 2", "1h 30m", "0m", ["web#5"]))
        self.assertIn("Text", body)
        self.assertEqual(self.status("B-001").column, "Done")
        self.assertEqual(self.view("build/board.md").count("[B-001]"), 1)
        shutil.rmtree(self.build / "topics/B-001-x")
        self.hq("views")
        self.assertIn("[B-001] x — Merged: 1 | 2 · [note](archive/B-001-x.md)", self.view("build/board.md"))
        self.assertIn("Open follow-ups (1)\n\n- Check after release ([B-001](archive/B-001-x.md))", self.view("build/resume.md"))
        self.assertRegex(self.hq("list", "--done"), r"^\d{4}-\d\d-\d\d \[B-001\] x — Merged: 1 \| 2 \(elapsed 0m, agent 1h 30m\)")
        self.assertIn("1 open follow-ups", self.hq("list"))
        self.assertEqual(self.hq("list", "--follow-ups").strip(), "[B-001] Check after release")
        self.assertIn("is archived", self.hq("set", "B-001", "--next", "x", rc=1))
        self.assertIn("B-002", self.hq("new", "build", "--slug", "y", "--title", "y"))

    def test_notes_and_balance_from_before_0_5_are_listed(self):
        (self.build / "archive/B-003-old.md").write_text("# Old thing\n")
        (self.build / "archive/B-002-older.md").write_text("# Older thing\n")
        (self.build / "timelog.md").write_text("| Date | ID | Phase | Result |\n|---|---|---|---|\n| 2026-01-02 | B-002 | Done | a \\| b |\n")
        self.assertEqual(self.hq("list", "build", "--done").splitlines(),
                         ["2026-01-02 [B-002] older — Done: a | b", "—          [B-003] old — Old thing"])

    def test_another_session_at_the_same_topic_is_reported(self):
        self.hq("new", "build", "--slug", "x", "--title", "x")
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "one"}):
            self.assertNotIn("another session", self.hq("set", "B-001", "--next", "a"))
            self.assertNotIn("another session", self.hq("set", "B-001", "--next", "b"))
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "two"}):
            self.assertIn("another session", self.hq("set", "B-001", "--next", "c"))
            self.assertNotIn("another session", self.hq("set", "B-001", "--next", "d"))

    def test_views_are_ignored_by_git_and_own_lines_stay(self):
        (self.notes / ".gitignore").write_text("*.png\n/Desk.md")
        self.hq("new", "build", "--slug", "x", "--title", "x")
        self.hq("views")
        lines = (self.notes / ".gitignore").read_text().splitlines()
        self.assertEqual([lines.count(x) for x in ("*.png", "/Desk.md", "/*/board.md", "/*/resume.md")], [1] * 4)

    def test_the_older_commands_write_the_status_files(self):
        self.assertIn("B-001", self.hq("next-id", "build"))
        out = self.hq("board", "build", "B-001", "backlog", "--slug", "dark-mode", "--line", "Dark mode toggle")
        self.assertIn("older command", out)
        self.assertEqual(self.status("B-001").text("title"), "Dark mode toggle")
        self.hq("board", "build", "B-001", "review", "--line", "- [B-001] dark-mode — Toggle https://github.com/acme/web/pull/7")
        t = self.status("B-001")
        self.assertEqual((t.column, t.prs, t.slug), ("Review", ["web#7"], "dark-mode"))
        self.assertIn("Review:", self.hq("resume", "build"))
        (self.build / "archive/B-001-dark-mode.md").write_text("# x\n")
        self.hq("summary", "build", "B-001", "Close", "merged")
        self.assertIn("Close: merged", self.hq("list", "--done"))
        self.hq("desk")


class Parallel(Work):
    """Real processes, as with several lead sessions."""

    def run_all(self, calls):
        def one(args):
            return subprocess.run([sys.executable, str(HERE / "hq.py"), *args], cwd=str(self.root), capture_output=True, text=True)
        with ThreadPoolExecutor(8) as pool:
            res = list(pool.map(one, calls))
        self.assertEqual([r.stderr for r in res if r.returncode], [])
        return [r.stdout for r in res]

    def test_no_topic_and_no_id_is_lost(self):
        out = self.run_all([["new", "build", "--slug", f"t{i}", "--title", f"T{i}", "--column", "design"] for i in range(40)])
        self.assertEqual(len({re.match(r"B-\d+", o).group(0) for o in out}), 40)
        ids = [f"B-{i:03d}" for i in range(1, 41)]
        for view in ("build/board.md", "build/resume.md"):
            self.assertEqual([i for i in ids if i not in self.view(view)], [])
        self.run_all([["set", i, "--column", "review"] for i in ids])
        self.assertIn("## Review (40)", self.view("build/board.md"))
        self.assertIn("## Review / approval (40)", self.view("Desk.md"))
        left = [p.name for p in self.notes.rglob(".*") if p.name != ".gitignore"]
        self.assertEqual(left, [])


class Loop(Work):
    def go(self, *args, rc=0):
        code, out = call(loop.main, *args)
        self.assertEqual(code, rc, out)
        return out

    def test_every_built_in_step_has_a_column(self):
        self.assertEqual([n for n, v in loop.load_graph()["nodes"].items() if "column" not in v], [])

    def test_the_column_follows_the_step(self):
        self.hq("new", "build", "--slug", "x", "--title", "x")
        self.assertNotIn("!", self.go("start", "B-001"))
        seen = []
        for s in ("research", "decision", "design", "tests", "implement", "gates"):
            self.go("step", "B-001", s)
            seen.append(self.status("B-001").column)
        self.assertEqual(seen, ["Research", "Decision", "Design", "In Progress", "In Progress", "In Progress"])
        self.assertIn("B-001 x — In Progress, step gates", self.view("build/resume.md"))
        self.go("end", "B-001")
        self.assertEqual(self.status("B-001").text("step"), "")

    def test_red_ci_leaves_the_desk_and_an_answer_clears_the_question(self):
        self.hq("new", "build", "--slug", "x", "--title", "x")
        self.go("start", "B-001", "--flow", "pr-maintenance")
        self.go("step", "B-001", "pr")
        self.hq("set", "B-001", "--waiting", "Merge?")
        self.assertIn("Merge?", self.view("Desk.md"))
        self.go("step", "B-001", "ci")
        self.assertNotIn("B-001", self.view("Desk.md"))
        self.assertEqual((self.status("B-001").column, self.status("B-001").text("waiting")), ("In Progress", ""))

    def test_a_question_stays_when_the_lead_goes_on_meanwhile(self):
        self.hq("new", "build", "--slug", "x", "--title", "x")
        self.go("start", "B-001")
        self.hq("set", "B-001", "--waiting", "Which name?")
        self.go("step", "B-001", "research")
        self.assertEqual(self.status("B-001").text("waiting"), "Which name?")

    def test_a_refused_step_changes_nothing(self):
        self.profile(gate("true"))
        self.hq("new", "build", "--slug", "x", "--title", "x")
        self.go("start", "B-001", "--flow", "fast")
        for s in ("design", "tests", "implement", "gates"):
            self.go("step", "B-001", s)
        self.go("step", "B-001", "review", rc=1)
        self.assertEqual(self.status("B-001").text("step"), "gates")

    def test_another_machine_goes_on_from_the_status_file(self):
        self.hq("new", "build", "--slug", "x", "--title", "x")
        self.go("start", "B-001", "--flow", "fast")
        self.go("step", "B-001", "design")
        (self.prof.state_dir / "loop/B-001.json").unlink()
        self.assertIn("B-001 [fast] is at Design", self.go("resume", "B-001"))
        self.go("step", "B-001", "tests")
        self.hq("new", "build", "--slug", "y", "--title", "y")
        self.assertIn("not in the loop", self.go("resume", "B-002", rc=1))

    def test_columns_of_a_project(self):
        own = self.root / ".agent-hq/loop.toml"
        own.write_text('[nodes.ci]\ncolumn = "Review"\n')
        self.go("check")
        own.write_text('[nodes.ci]\ncolumn = "Nope"\n')
        self.assertIn("column must be one of", self.go("check", rc=1))

    def test_without_a_status_file_the_step_still_counts(self):
        self.assertIn("! status not updated", self.go("start", "B-900"))
        (self.build / "board.md").write_text(OLD_BOARD)
        self.assertIn("hq.py migrate", self.go("step", "B-900", "research"))
        self.assertEqual(self.view("build/board.md"), OLD_BOARD)


class Migrate(Work):
    def setUp(self):
        super().setUp()
        (self.build / "board.md").write_text(OLD_BOARD)
        (self.build / "resume.md").write_text("# Resume\n\n## B-090\n- ask Alex\n")
        (self.notes / "office/board.md").write_text("# Board\n\n## Backlog\n\n## Done\n")
        (self.notes / "office/resume.md").write_text("# Resume\n\n_No active topics._\n")
        (self.build / "archive/B-014-archived.md").write_text("# x\n")
        for name in ("B-090-stageshow", "B-085-mascot", "B-070-forgotten"):
            (self.build / "topics" / name).mkdir()
        loop.write_state(self.prof, {"topic": "B-090", "flow": "feature", "node": "pr", "history": [{"node": "pr", "at": "t"}]})

    def files(self):
        return {str(p.relative_to(self.notes)): p.read_text() for p in self.notes.rglob("*") if p.is_file()}

    def test_nothing_is_written_before_the_migration(self):
        before = self.files()
        for args in (["new", "build", "--slug", "x", "--title", "x"], ["set", "B-090", "--next", "x"], ["views"], ["list"],
                     ["board", "build", "B-090", "done"]):
            self.assertIn("hq.py migrate", self.hq(*args, rc=1))
        self.assertIn("Dry run", self.hq("migrate", "--dry-run"))
        self.assertEqual(self.files(), before)

    def test_open_lines_become_status_files(self):
        out = self.hq("migrate")
        got = {t.id: (t.column, t.slug, t.text("title")) for t in T.load(self.notes)}
        self.assertEqual(got, {
            "B-089": ("Backlog", "drop-settings", "later"), "B-007": ("Decision", "runs-tab", "waiting for decision"),
            "B-090": ("Review", "stageshow", "PR open"), "B-085": ("Done", "mascot", "merged"),
            "B-060": ("Backlog", "some-idea-without-a-slug", "Some idea without a slug"), "B-070": ("Backlog", "forgotten", "forgotten")})
        self.assertEqual((self.status("B-090").prs, self.status("B-090").text("step")), (["web#12"], "pr"))
        for needle in ("B-085: 2 lines on the board: Review (mascot), Done (mascot). Took Done", "B-060: stands under a heading",
                       "B-050: done, but neither", "B-070: has a folder but no line", "go through resume-old.md"):
            self.assertIn(needle, out)
        self.assertEqual(self.view("build/board-old.md"), OLD_BOARD)
        self.assertIn("ask Alex", self.view("build/resume-old.md"))
        self.assertFalse((self.notes / "office/board-old.md").exists())
        self.assertIn("B-091", self.hq("new", "build", "--slug", "x", "--title", "x"))

    def test_one_id_for_two_topics(self):
        (self.build / "board.md").write_text("## Review\n- [B-090] stageshow — demo\n## Done\n- [B-090] other-thing — merged\n")
        (self.build / "archive/B-090-other-thing.md").write_text("# Other\n")
        (self.build / "topics/B-090-stageshow/timelog.md").write_text("- 2026-01-02 10:00 B-090 x\n")
        self.assertIn("only the line of B-090-stageshow", self.hq("migrate"))
        self.assertEqual((self.status("B-090").column, self.status("B-090").text("updated")), ("Review", "2026-01-02 10:00"))
        self.assertIn("[B-090] other-thing", self.hq("list", "--done"))
        self.assertIn("archive/B-090-stageshow.md: write it first", self.hq("close", "B-090", "x", rc=1))

    def test_a_second_run_changes_nothing(self):
        self.hq("migrate")
        before = self.files()
        self.assertIn("0 topic(s)", self.hq("migrate"))
        self.assertEqual(self.files(), before)

    def test_goes_on_after_an_interruption(self):
        with mock.patch.object(T, "save", side_effect=[None, OSError("disk")]), self.assertRaises(OSError):
            self.hq("migrate")
        self.hq("migrate")
        self.assertEqual(len(T.load(self.notes)), 6)

    def test_with_git_one_commit_takes_the_views_out(self):
        sh(self.notes, "git", "init", "-q", "-b", "main")
        for k, v in (("user.name", "t"), ("user.email", "t@example.com")):
            sh(self.notes, "git", "config", k, v)
        sh(self.notes, "git", "add", "-A")
        sh(self.notes, "git", "commit", "-qm", "before")
        self.hq("migrate")
        self.hq("commit", "migrate")
        tracked = sh(self.notes, "git", "ls-files").splitlines()
        self.assertIn("build/board-old.md", tracked)
        self.assertEqual([v for v in T.VIEWS if v in tracked], [])
        self.assertEqual(sh(self.notes, "git", "status", "--porcelain"), "")
        self.assertTrue((self.notes / "Desk.md").is_file())


if __name__ == "__main__":
    unittest.main()
