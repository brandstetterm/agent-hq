"""Tests for pr_watch.py. Run: python3 -m unittest discover -s scripts"""
import contextlib
import io
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pr_watch as w  # noqa: E402
from _fixture import Project, call  # noqa: E402

BOTS = [{"name": "Lint bot", "login": "linty", "ignore": r"\b0 finding"}, {"name": "any", "login": "", "ignore": r"<!-- clean -->"}]


def run(name, conclusion="SUCCESS", status="COMPLETED", at="1"):
    return {"__typename": "CheckRun", "name": name, "workflowName": "CI", "status": status, "conclusion": conclusion, "startedAt": at}


def raw(checks=(), head="h1", state="OPEN", mergeable="MERGEABLE", comments=(), inline=(), reviews=()):
    return {"pr": {"number": 7, "url": "u", "title": "t", "state": state, "isDraft": True, "mergeable": mergeable,
                   "headRefOid": head, "reviewDecision": "", "statusCheckRollup": list(checks)},
            "comments": list(comments), "inline": list(inline), "reviews": list(reviews)}


def note(i, who="anna", body="please change", at="1", **kw):
    return {"id": i, "user": {"login": who}, "body": body, "updated_at": at, "html_url": f"url{i}", **kw}


class Digest(unittest.TestCase):
    def feed(self, *polls):
        """Events per poll, 5 minutes apart."""
        prev, out = {}, []
        for i, r in enumerate(polls):
            prev, ev = w.digest(r, "me", prev, 1000.0 + i * 300, BOTS)
            out.append(ev)
        return out

    def test_latest_run_of_a_check_counts(self):
        c = w.checks([run("a", "FAILURE", at="1"), run("a", at="2"), run("b", "", "IN_PROGRESS"), run("c", "SKIPPED"),
                      {"__typename": "StatusContext", "context": "ext", "state": "FAILURE"}])
        self.assertEqual(c, {"pass": ["a", "c"], "fail": ["ext"], "pending": ["b"]})

    def test_red_waits_for_the_rest_then_once_per_commit(self):
        red, busy = run("lint", "FAILURE"), run("e2e", "", "IN_PROGRESS")
        ev = self.feed(raw([red, busy]), raw([red, run("e2e")]), raw([red, run("e2e")]), raw([red], head="h2"))
        self.assertEqual([len(e) for e in ev], [0, 1, 0, 1])
        self.assertIn("CI red: lint", ev[1][0])

    def test_red_does_not_wait_forever(self):
        ev = self.feed(*[raw([run("lint", "FAILURE"), run("e2e", "", "QUEUED")])] * 5)
        self.assertEqual([len(e) for e in ev], [0, 0, 0, 1, 0])
        self.assertIn("1 still running", ev[3][0])

    def test_green_needs_two_equal_polls(self):
        ev = self.feed(raw(), raw([run("a")]), *[raw([run("a"), run("b")])] * 3)
        self.assertEqual([len(e) for e in ev], [0, 0, 0, 1, 0])
        self.assertIn("CI green (2 checks)", ev[3][0])

    def test_conflict_once_until_resolved(self):
        c = raw(mergeable="CONFLICTING")
        self.assertEqual([len(e) for e in self.feed(c, raw(mergeable="UNKNOWN"), c, raw(), c)], [1, 0, 0, 0, 1])

    def test_notes_of_others_new_and_edited(self):
        bot = "<!-- x -->\nReview: {} finding(s)"
        first = raw(comments=[note(1), note(2, who="me"), note(3, "linty[bot]", bot.format(0))], inline=[note(4, path="a.ts")],
                    reviews=[note(5, state="COMMENTED", body=""), note(6, state="CHANGES_REQUESTED", body="not like this")])
        edited = raw(comments=[note(1), note(3, "linty[bot]", bot.format(2), at="2")], inline=[note(4, path="a.ts")])
        ev = self.feed(first, first, edited)
        self.assertEqual([len(e) for e in ev], [3, 0, 1])
        self.assertIn("code comment by anna a.ts", ev[0][1])
        self.assertIn("CHANGES_REQUESTED", ev[0][2])
        self.assertIn("comment by Lint bot: Review: 2", ev[2][0])

    def test_a_bot_pattern_holds_for_its_login_only(self):
        ev = self.feed(raw(comments=[note(1, body="0 findings, but look at this"), note(2, "other", "<!-- clean -->")]))
        self.assertEqual(len(ev[0]), 1)

    def test_pages(self):
        self.assertEqual(w.pages("[1,2]\n[3]"), [1, 2, 3])


class Watch(Project):
    def setUp(self):
        super().setUp()
        self.now, self.waits = 0.0, []

    def watch(self, polls, specs=("7",), during=None):
        it = iter(polls)

        def fetch(repo, n):
            r = next(it)
            if isinstance(r, Exception):
                raise r
            return r

        def sleep(s):
            self.now += s
            self.waits.append(s)
            self.assertTrue(w.is_watching(w.load(self.prof, "B-900")))
            if during:
                during()

        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = w.watch(self.prof, "B-900", list(specs), fetch=fetch, me="me", sleep=sleep, clock=lambda: self.now)
        return rc, out.getvalue()

    def test_ends_on_an_event_and_goes_on_where_it_stopped(self):
        rc, out = self.watch([raw(), raw(comments=[note(1)])])
        self.assertEqual((rc, "comment by anna" in out), (0, True))
        self.assertFalse(w.view(self.prof, "B-900")["isWatching"])
        self.assertIn("run_in_background", w.hint(self.prof, "B-900"))
        self.assertNotIn("--pr", w.hint(self.prof, "B-900"))
        rc, out = self.watch([raw(comments=[note(1)]), raw(comments=[note(1)], state="MERGED")], specs=())
        self.assertIn("#7 merged", out)
        self.assertNotIn("anna", out)
        self.assertEqual(w.hint(self.prof, "B-900"), "")

    def test_polls_every_minute_only_while_checks_run(self):
        busy, green = raw([run("a", "", "IN_PROGRESS")]), raw([run("a")])
        rc, out = self.watch([raw(), busy, green, green])  # no check yet, running, green, green confirmed
        self.assertEqual((rc, "CI green" in out, self.waits), (0, True, [60, 60, 60]))
        self.waits = []
        self.watch([green, green, raw([run("a")], state="MERGED")], specs=())
        self.assertEqual(self.waits, [300, 300])
        self.waits = []  # a repo without CI: fast only for the first minutes
        self.watch([raw()] * 7 + [raw(state="CLOSED")], specs=("8",))
        self.assertEqual(self.waits, [60] * 5 + [300, 300])

    def test_an_error_is_retried_then_reported(self):
        rc, out = self.watch([w.WatchError("HTTP 502"), raw(), raw(state="CLOSED")])
        self.assertEqual((rc, "without a merge" in out), (0, True))
        rc, out = self.watch([w.WatchError("bad credentials")] * 6, specs=("8",))
        self.assertEqual((rc, "bad credentials" in out), (1, True))

    def test_a_newer_watcher_takes_over(self):
        newer = lambda: w.save(self.prof, {**w.load(self.prof, "B-900"), "pid": os.getppid()})  # noqa: E731
        self.assertEqual(self.watch([raw(), raw(comments=[note(1)])], during=newer), (3, ""))
        self.assertEqual(w.load(self.prof, "B-900")["prs"]["acme/web#7"]["seen"]["notes"], [])

    def test_the_same_number_in_two_repos(self):
        rc, out = self.watch([raw(comments=[note(1)]), raw(comments=[note(2)])], specs=("web#7", "acme/api#7"))
        self.assertIn("- web#7 comment", out)
        self.assertIn("- api#7 comment", out)

    def test_pr_spellings(self):
        for spec in ("7", "web#7", "acme/web#7", "https://github.com/acme/web/pull/7/files"):
            self.assertEqual(w.parse_pr(self.prof, spec), ("acme/web", 7))
        for spec in ("nope#7", "seven"):
            with self.assertRaises(w.WatchError):
                w.parse_pr(self.prof, spec)
        self.REPOS += '[[repos]]\nkey = "api"\npath = "api"\ngithub = "acme/api"\n'
        self.profile()
        with self.assertRaises(w.WatchError):
            w.parse_pr(self.prof, "7")

    def test_needs_a_pr_first(self):
        self.assertIn("has no open PR", call(w.main, "B-900")[1])
        self.assertIsNone(w.view(self.prof, "B-900"))


if __name__ == "__main__":
    unittest.main()
