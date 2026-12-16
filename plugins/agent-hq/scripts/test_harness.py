"""hq.py harness (generated files for OpenCode and Codex) and the git pre-push hook."""
import json
import os
import subprocess
import unittest
from pathlib import Path
from unittest import mock

import gates
import harness
import hq
import topics
from _fixture import Project, call, commit, gate, sh

P = gates.P


class Install(Project):
    def setUp(self):
        super().setUp()
        sh(self.root, "git", "init", "-q", "-b", "main")
        self.REPOS += 'stack = "nextjs"\n'
        self.profile(head='[harness.opencode]\nstrong = "acme/big"\nreviewer = "other/judge"\n[harness.codex]\nlight = "mini"\n')

    def hq(self, *args):
        return call(hq.main, "harness", *args)

    def text(self, rel):
        return (self.root / rel).read_text(encoding="utf-8")

    def test_skills_point_to_the_plugin_and_use_names_every_harness_knows(self):
        self.assertEqual(self.hq("install", "opencode")[0], 0)
        lead = self.text(".agents/skills/agent-hq-build-lead/SKILL.md")
        self.assertTrue(lead.startswith("---\nname: agent-hq-build-lead\n"))
        self.assertIn(f"{harness.CORE}/process/contracts/lead.md", lead)
        for f in [*(self.root / ".agents").rglob("*.md"), *(self.root / ".opencode").rglob("*.md")]:
            self.assertNotRegex(f.read_text(encoding="utf-8"), r"CLAUDE_PLUGIN_ROOT|agent-hq:[a-z]|stack-[a-z]+:[a-z]", str(f))
        for layer in ("stack-typescript-typescript", "stack-react-react", "stack-nextjs-nextjs"):
            self.assertTrue((self.root / ".agents/skills" / layer / "SKILL.md").is_file())
        self.assertFalse((self.root / ".agents/skills/stack-python-python").exists())
        self.assertFalse((self.root / ".codex").exists())

    def test_models_come_from_the_role_then_from_what_it_needs(self):
        self.hq("install", "opencode", "codex")
        self.assertIn('model: "other/judge"', self.text(".opencode/agents/agent-hq-reviewer.md"))
        self.assertIn('model: "acme/big"', self.text(".opencode/agents/agent-hq-implementer.md"))
        self.assertNotIn("model:", self.text(".opencode/agents/agent-hq-researcher.md").split("---")[1])
        self.assertEqual(P.toml_loads(self.text(".codex/agents/agent-hq-archivist.toml"))["model"], "mini")

    def test_read_only_roles_stay_read_only(self):
        self.hq("install", "opencode", "codex")
        self.assertIn("edit: deny", self.text(".opencode/agents/agent-hq-reviewer.md"))
        self.assertNotIn("edit: deny", self.text(".opencode/agents/agent-hq-implementer.md"))
        for f in (self.root / ".codex/agents").glob("*.toml"):
            role = P.toml_loads(f.read_text(encoding="utf-8"))
            self.assertTrue(role["name"] and role["description"] and role["developer_instructions"])

    def test_guards_of_the_stack_come_along(self):
        self.hq("install", "opencode", "codex")
        for rel in (".opencode/plugins/agent-hq.js", ".codex/hooks.json"):
            self.assertIn("guard_typescript.py", self.text(rel))
            self.assertIn("agent-hq/hooks/guard.py", self.text(rel))
            self.assertNotIn("__", self.text(rel))

    def test_second_run_changes_nothing_and_git_sees_nothing(self):
        before = sh(self.root, "git", "status", "--porcelain")
        self.hq("install", "opencode", "codex")
        self.assertEqual(sh(self.root, "git", "status", "--porcelain"), before)
        exclude = self.text(".git/info/exclude")
        rc, out = self.hq("install")
        self.assertEqual((rc, self.text(".git/info/exclude")), (0, exclude))
        self.assertIn("up to date: opencode, codex", out)
        self.assertEqual(self.hq("check")[0], 0)

    def test_files_of_others_are_never_touched(self):
        own = self.root / ".codex" / "hooks.json"
        own.parent.mkdir()
        own.write_text("{}")
        rc, out = self.hq("install", "codex")
        self.assertEqual((rc, own.read_text()), (1, "{}"))
        self.assertIn("! .codex/hooks.json", out)
        edited = self.root / ".codex/agents/agent-hq-expert.toml"
        edited.write_text(edited.read_text() + "# mine\n")
        self.hq("remove")
        self.assertEqual((own.read_text(), edited.exists()), ("{}", True))
        self.assertFalse((self.root / ".agents").exists())

    def test_remove_one_keeps_the_other(self):
        self.hq("install", "opencode", "codex")
        self.hq("remove", "codex")
        self.assertFalse((self.root / ".codex").exists())
        self.assertTrue((self.root / ".agents/skills/agent-hq-build-lead/SKILL.md").exists())
        self.hq("remove")
        self.assertFalse((self.root / ".opencode").exists())
        self.assertNotIn("agent-hq", self.text(".git/info/exclude"))

    def test_changed_profile_is_reported(self):
        self.hq("install", "codex")
        self.profile(head='[harness.codex]\nlight = "other"\n')
        rc, out = self.hq("check")
        self.assertEqual(rc, 1)
        self.assertIn("agent-hq-archivist.toml", out)

    def test_unknown_names(self):
        self.assertIn("name a harness", self.hq("install", "acme")[1])
        self.profile(head='[harness.acme]\nstrong = "x"\n')
        self.assertIn("[harness.acme] is unknown", self.hq("check")[1])

    def test_session_of_each_harness(self):
        for env, want in (({}, ""), ({"CLAUDE_CODE_SESSION_ID": "a"}, "a"), ({"CLAUDE_CODE_SESSION_ID": "a", "CODEX_SESSION_ID": "b"}, "b"),
                          ({"AGENT_HQ_SESSION_ID": "c"}, "c")):
            with mock.patch.dict(os.environ, env):
                os.environ.pop("CODEX_SESSION_ID", None) if "CODEX_SESSION_ID" not in env else None
                self.assertEqual(topics.session_id(), want)


class PrePush(Project):
    def setUp(self):
        super().setUp()
        self.profile(gate("true"))
        self.remote = self.root.parent / "remote.git"
        sh(self.root, "git", "init", "-q", "--bare", self.remote)
        sh(self.web, "git", "remote", "add", "origin", self.remote)
        self.assertEqual(call(gates.main, "hook", "--wt", self.web)[0], 0)

    def push(self, *args, cwd=None, **env):
        r = subprocess.run(["git", "push", "-q", "origin", *args], cwd=cwd or self.wt, capture_output=True, text=True, env={**os.environ, **env})
        return r.returncode, r.stderr

    def test_git_itself_refuses_without_green_gates(self):
        rc, err = self.push("feat/x")
        self.assertNotEqual(rc, 0)
        self.assertIn("push gate, feat/x: no gate record", err)
        self.gates("--handoff")
        self.assertEqual(self.push("feat/x"), (0, ""))
        commit(self.wt)
        self.assertIn("HEAD is", self.push("feat/x")[1])
        self.assertEqual(self.push("feat/x", AGENT_HQ_ALLOW_UNGATED_PUSH="1")[0], 0)

    def test_base_branch_tags_and_deletions_pass(self):
        self.assertEqual(self.push("main", cwd=self.web)[0], 0)
        sh(self.wt, "git", "tag", "v1")
        self.assertEqual(self.push("v1")[0], 0)
        self.push("feat/x", AGENT_HQ_ALLOW_UNGATED_PUSH="1")
        self.assertEqual(self.push("--delete", "feat/x")[0], 0)

    def test_branch_of_another_worktree(self):
        self.gates("--handoff")
        self.assertIn("push it from its own worktree", self.push("feat/x", cwd=self.web)[1])

    def test_warn_and_off(self):
        self.profile(gate("true"), head='[loop]\nenforce = "warn"\n')
        rc, err = self.push("feat/x")
        self.assertEqual(rc, 0)
        self.assertIn("no gate record", err)

    def test_hooks_of_the_project_stay(self):
        call(gates.main, "hook", "--wt", self.web, "--remove")
        p = self.web / ".git" / "hooks" / "pre-push"
        self.assertFalse(p.exists())
        p.write_text("#!/bin/sh\n")
        rc, out = call(gates.main, "hook", "--wt", self.web)
        self.assertEqual((rc, p.read_text()), (1, "#!/bin/sh\n"))
        self.assertIn("pre-push || exit 1", out)
        p.unlink()
        sh(self.web, "git", "config", "core.hooksPath", ".husky/_")
        self.assertEqual(call(gates.main, "hook", "--wt", self.web)[0], 1)


if __name__ == "__main__":
    unittest.main()
