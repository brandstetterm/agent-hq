"""Tests for loop.py. Run: python3 -m unittest discover -s scripts"""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import loop  # noqa: E402
from _fixture import Project, call, gate  # noqa: E402


class Graph(Project):
    def own(self, text):
        (self.root / ".agent-hq/loop.toml").write_text(text)
        return call(loop.main, "check")

    def test_the_built_in_graph_is_valid(self):
        g = loop.load_graph()
        self.assertEqual(loop.graph_errors(g), [])
        self.assertEqual(loop.allowed(g, "fast", "intake"), ["design"])
        for node in ("gates", "review", "handoff", "pr", "ci"):
            self.assertIn("implement", loop.allowed(g, "bugfix", node))

    def test_a_project_changes_single_keys_and_adds_steps(self):
        rc, out = self.own('[nodes.ci]\nlabel = "Bot round"\n[nodes.review]\nnext = ["security", "implement"]\n'
                           '[nodes.security]\nkind = "agent"\nlabel = "Security"\ndo = "x"\nnext = ["handoff", "implement"]\n'
                           '[flows.hotfix]\nstart = "implement"\n')
        self.assertEqual(rc, 0, out)
        g = loop.load_graph(self.prof)
        self.assertEqual((g["nodes"]["ci"]["label"], g["nodes"]["ci"]["next"]), ("Bot round", ["implement", "pr"]))
        self.assertEqual(loop.allowed(g, "feature", "review"), ["security", "implement"])

    def test_a_way_to_the_pr_without_gates_is_refused(self):
        for text in ('[nodes.implement]\nnext = ["gates", "pr"]\n', '[flows.fast]\nskip = ["gates", "handoff"]\n'):
            rc, out = self.own(text)
            self.assertEqual((rc, "without a gate step" in out), (1, True), out)

    def test_mistakes_are_named(self):
        for text, word in (('[nodes.x]\nkind = "agent"\n', "label is missing"), ('[nodes.ci]\nnext = ["nope"]\n', "no step 'nope'"),
                           ('[nodes.ci]\ncolour = "red"\n', "key colour"), ('[node.ci]\nlabel = "x"\n', "unknown table"),
                           ('[flows.fast]\nstart = "nope"\n', "no step 'nope'"), ("[nodes.ci\n", "loop.toml")):
            rc, out = self.own(text)
            self.assertEqual((rc, word in out), (1, True), out)


class Steps(Project):
    def go(self, *args):
        return call(loop.main, *args)

    def at(self, node, tid="B-900"):
        loop.write_state(self.prof, {"topic": tid, "flow": "feature", "node": node, "history": [{"node": node, "at": "t"}]})

    def test_start_step_where_end(self):
        self.assertIn("next: research, design", self.go("start", "B-900")[1])
        self.assertEqual(self.go("start", "B-900")[0], 1)
        rc, out = self.go("step", "B-900", "pr")
        self.assertEqual((rc, "Allowed: research, design" in out), (1, True))
        self.assertEqual(self.go("step", "B-900", "design")[0], 0)
        self.assertIn("is at Design", self.go("where")[1])
        self.go("end", "B-900")
        self.assertIn("no topics", self.go("where")[1])
        with self.assertRaises(SystemExit):
            self.go("start", "../x")

    def test_a_gate_step_is_left_only_with_green_gates(self):
        self.profile(gate("true"))
        self.at("gates")
        self.assertIn("needs the worktree", self.go("step", "B-900", "review")[1])
        self.assertIn("no gate record", self.go("step", "B-900", "review", "--wt", self.wt)[1])
        self.gates()
        self.assertEqual(self.go("step", "B-900", "review", "--wt", self.wt)[0], 0)
        self.at("handoff")
        self.assertIn("--handoff", self.go("step", "B-900", "pr", "--wt", self.wt)[1])
        self.gates("--handoff")
        self.assertEqual(self.go("step", "B-900", "pr", "--wt", self.wt)[0], 0)

    def test_red_goes_back_without_a_record_and_warn_lets_pass(self):
        self.profile(gate("false"))
        self.at("gates")
        self.assertEqual(self.go("step", "B-900", "implement")[0], 0)
        self.profile(gate("false"), head='[loop]\nenforce = "warn"\n')
        self.at("gates")
        rc, out = self.go("step", "B-900", "review", "--wt", self.wt)
        self.assertEqual((rc, "! " in out), (0, True))

    def test_without_gates_in_the_profile_the_step_is_free(self):
        self.at("gates")
        self.assertEqual(self.go("step", "B-900", "review", "--wt", self.wt)[0], 0)

    def test_the_session_that_moves_a_topic_owns_it(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "one"}):
            self.go("start", "B-900")
        self.go("step", "B-900", "design")
        self.assertEqual(loop.read_state(self.prof, "B-900")["sid"], "one")
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "two"}):
            self.go("resume", "B-900")
        self.assertEqual(loop.read_state(self.prof, "B-900")["sid"], "two")

    def test_from_inside_a_worktree_the_same_state_is_used(self):
        self.go("start", "B-900")
        os.chdir(self.wt)
        self.assertIn("B-900", self.go("where")[1])

    def test_export_holds_gates_prs_and_labels(self):
        self.profile(gate("true"))
        self.gates()
        self.at("gates")
        self.prof.state_path("loop", "broken.json").write_text("{")
        doc = json.loads(self.go("export")[1])
        (t,) = doc["topics"]
        self.assertEqual((t["gates"][0]["results"][0]["status"], t["pr"]), ("pass", None))
        self.assertIn({"from": "gates", "to": "implement", "label": "fail"}, doc["flows"]["fast"]["edges"])
        self.assertTrue(doc["stateDir"].endswith(".agent-hq/.state"))

    def test_a_step_the_graph_lost_is_explained(self):
        self.at("gone")
        self.assertIn("the graph no longer has", self.go("where")[1])
        self.assertEqual(self.go("export")[0], 0)

    def test_mermaid_marks_the_step_and_goes_to_the_topic_folder(self):
        self.at("pr")
        self.assertEqual(self.go("mermaid", "B-900", "--write")[0], 1)
        folder = self.root / "notes/build/topics/B-900-x"
        folder.mkdir(parents=True)
        self.assertEqual(self.go("mermaid", "B-900", "--write")[0], 0)
        text = (folder / "loop.md").read_text()
        self.assertIn('n_gates -->|"fail"| n_implement', text)
        self.assertIn("class n_pr current", text)

    def test_at_the_pr_it_says_how_to_watch(self):
        self.at("pr")
        self.assertIn("pr_watch.py B-900 --pr", self.go("where")[1])


if __name__ == "__main__":
    unittest.main()
