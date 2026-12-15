"""Tests for the push gate (guard.py rule f) and the Stop hook. Run: python3 -m unittest discover -s hooks"""
import importlib.util
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "scripts")]
import loop  # noqa: E402
import loop_stop  # noqa: E402
from _fixture import Project, commit, gate, sh  # noqa: E402

_spec = importlib.util.spec_from_file_location("agent_hq_guard_f", HERE / "guard.py")
G = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(G)  # type: ignore[union-attr]


class PushGate(Project):
    def setUp(self):
        super().setUp()
        self.profile(gate("true"))

    def ask(self, command, cwd=None):
        """None (passes), the deny reason, or the notice."""
        out = G.evaluate({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd or self.wt)})
        return out and (out.get("systemMessage") or out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_targets(self):
        t = lambda c: [(k, str(d)) for k, d in G.push_targets(c, Path("/a"))]  # noqa: E731
        self.assertEqual(t("git push -u origin x"), [("push", "/a")])
        self.assertEqual(t('cd "/b c" && git push && gh pr create --draft --body "git push"'), [("push", "/b c"), ("pr", "/b c")])
        self.assertEqual(t('WT=/w; git -C "$WT" push; git -C ${WT}/x push'), [("push", "/w"), ("push", "/w/x")])
        self.assertEqual(t("git commit -m 'git push' && git push --dry-run; git push origin --delete x; git push --tags"), [])

    def test_no_record_denies_with_the_command_to_run(self):
        why = self.ask("git push -u origin feat/x")
        self.assertIn("no gate record", why)
        self.assertIn(f"run --wt {self.wt} --handoff", why)

    def test_first_push_needs_handoff_later_ones_do_not(self):
        self.gates()
        self.assertIn("needs the handoff gates", self.ask("git push"))
        self.assertIsNone(self.ask("gh pr create --draft"))
        self.gates("--handoff")
        self.assertIsNone(self.ask(f"cd '{self.wt}' && git push", cwd="/"))
        sh(self.wt, "git", "update-ref", "refs/remotes/origin/feat/x", "HEAD")
        commit(self.wt, "fix")
        self.assertIn("gate record is for", self.ask("git push"))
        self.gates()
        self.assertIsNone(self.ask("git push"))
        log = (self.root / ".agent-hq/.state/push-gate.jsonl").read_text().splitlines()
        self.assertEqual([json.loads(x)["decision"] for x in log], ["deny", "allow", "allow", "deny", "allow"])

    def test_a_denied_push_is_not_hidden_behind_an_api_question(self):
        self.assertIn("no gate record", self.ask("gh api -X POST repos/o/r/x && git push"))

    def test_warn_off_override(self):
        self.assertIsNone(self.ask("AGENT_HQ_ALLOW_UNGATED_PUSH=1 git push"))
        self.profile(gate("true"), head='[loop]\nenforce = "warn"\n')
        self.assertIn("pushed without green gates", self.ask("git push"))
        self.profile(gate("true"), head='[loop]\nenforce = "off"\n')
        self.assertIsNone(self.ask("git push"))

    def test_not_gated(self):
        self.assertIsNone(self.ask("git push", cwd=self.web))  # the base branch
        self.profile()  # no [[gates]]: as before
        self.assertIsNone(self.ask("git push"))
        self.profile(gate("true"))
        other = self.root / "other"
        other.mkdir()
        sh(other, "git", "init", "-q", "-b", "x")
        self.assertIsNone(self.ask("git push", cwd=other))


class Stop(Project):
    def stop(self, text="done", sid="me", **kw):
        return loop_stop.decide({"session_id": sid, "last_assistant_message": text, "cwd": str(self.root), **kw})

    def at(self, node, sid="me"):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": sid}):
            loop.write_state(self.prof, {"topic": "B-900", "flow": "feature", "node": node, "history": []})

    def test_blocks_once_in_the_middle_of_a_step(self):
        self.at("implement")
        out = self.stop()
        self.assertEqual(out["decision"], "block")
        self.assertIn("B-900 [feature] is at Implement", out["reason"])
        self.assertIsNone(self.stop(stop_hook_active=True))
        self.assertIsNone(self.stop("WORKING: waiting for WP-02"))

    def test_rests_at_the_owner_and_ignores_other_sessions(self):
        self.at("implement")
        self.assertIsNone(self.stop(sid="someone else"))
        for node in ("decision", "pr", "done"):
            self.at(node)
            self.assertIsNone(self.stop(), node)
        self.assertIsNone(self.stop(sid=None))

    def test_warn_and_off(self):
        self.at("implement")
        self.profile(head='[loop]\nenforce = "warn"\n')
        self.assertIn("systemMessage", self.stop())
        self.profile(head='[loop]\nenforce = "off"\n')
        self.assertIsNone(self.stop())

    def test_the_hook_as_claude_code_runs_it_fails_open(self):
        for text in ("not json", json.dumps({"session_id": "x", "cwd": "/"})):
            r = subprocess.run([sys.executable, str(HERE / "loop_stop.py")], input=text, capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main()
