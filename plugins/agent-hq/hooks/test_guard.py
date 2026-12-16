"""Tests for guard.py (feeds sample hook JSON). Run: python3 -m unittest (or pytest) in this folder."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("agent_hq_guard", HERE / "guard.py")
G = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(G)  # type: ignore[union-attr]

PROFILE = """
[project]
name = "Example"
owner = "Alex"

[work]
root = "notes"

[review]
max_rounds = 2

[guardrails]
read_max_lines = 10
read_only_roles = ["researcher", "reviewer", "Explore"]
"""


def bash(command: str, cwd: str = "/tmp", agent_type: str = None) -> dict:
    d = {"session_id": "s", "cwd": cwd, "hook_event_name": "PreToolUse", "tool_name": "Bash",
         "tool_input": {"command": command, "description": "x"}, "tool_use_id": "t"}
    if agent_type:
        d["agent_id"], d["agent_type"] = "a1", agent_type
    return d


def read(path: str, cwd: str = "/tmp", agent_type: str = None, **extra) -> dict:
    d = {"session_id": "s", "cwd": cwd, "hook_event_name": "PreToolUse", "tool_name": "Read",
         "tool_input": {"file_path": path, **extra}, "tool_use_id": "t"}
    if agent_type:
        d["agent_id"], d["agent_type"] = "a1", agent_type
    return d


def reason(out) -> str:
    assert out is not None, "expected a deny"
    h = out["hookSpecificOutput"]
    assert h["hookEventName"] == "PreToolUse" and h["permissionDecision"] == "deny"
    return h["permissionDecisionReason"]


class EnvIsolated(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {})
        self.env.start()
        for k in ("AGENT_HQ_PROFILE", "AGENT_HQ_ALLOW_FULL_READ", "AGENT_HQ_ALLOW_BOT_ROUND", "CLAUDE_PROJECT_DIR"):
            os.environ.pop(k, None)

    def tearDown(self):
        self.env.stop()


class CommandRuleTests(EnvIsolated):
    DENIED = [
        "git commit --no-verify -m x",
        "git commit -m 'msg' --no-verify",
        "git commit -n -m x",
        "git commit -nm x",
        "git -C web push --no-verify origin feature",
        "cd web && git push --no-verify",
        "gh pr merge 12 --squash",
        "echo ok; gh pr merge 12",
        "gh pr ready 12",
        "FOO=1 gh pr ready",
        "pkill -f next",
        "sudo killall node",
        "ls && pkill node",
        "lsof -ti:3000 | xargs kill",
        "kill $(lsof -t -i tcp:3000)",
        "lsof -nti tcp:3000",
    ]
    ALLOWED = [
        "git commit -m 'fix: x'",
        "git push -n origin feature",                       # dry run, not no-verify
        "git push origin feature",
        "git commit --amend --no-edit",
        "gh pr view 12",
        "gh pr ready 12 --undo",
        "gh pr create --draft",
        "git commit -m 'docs: explain why gh pr merge is blocked'",
        'git commit -m "never use --no-verify or pkill"',
        "echo gh pr merge",
        "grep -rn 'pkill' scripts/",
        "git commit -F - <<'EOF'\nchore: note\n\ngh pr merge stays manual; pkill is blocked\nEOF",
        "git commit -m \"$(cat <<'EOF'\nfix: x\n\nno gh pr ready here\nEOF\n)\"",
        "lsof -ti tcp:3000 -sTCP:LISTEN",
        "lsof -i tcp:3000",
        "kill 12345",
        "cat notes/pkill.md",
    ]

    def test_denied(self):
        for cmd in self.DENIED:
            with self.subTest(cmd=cmd):
                r = reason(G.evaluate(bash(cmd), profile=None))
                self.assertTrue(r.startswith("agent-hq guard: "))

    def test_allowed(self):
        for cmd in self.ALLOWED:
            with self.subTest(cmd=cmd):
                self.assertIsNone(G.evaluate(bash(cmd), profile=None))

    def test_reasons_are_actionable(self):
        self.assertIn("kill <pid>", reason(G.evaluate(bash("pkill node"), profile=None)))
        self.assertIn("-sTCP:LISTEN", reason(G.evaluate(bash("lsof -ti:3000"), profile=None)))
        self.assertIn("owner", reason(G.evaluate(bash("gh pr merge 1"), profile=None)))
        self.assertIn("Fix what the hook reports", reason(G.evaluate(bash("git commit -n"), profile=None)))

    def test_other_tools_and_events_pass(self):
        self.assertIsNone(G.evaluate({"tool_name": "Edit", "tool_input": {}}, profile=None))
        self.assertIsNone(G.evaluate({**bash("pkill x"), "hook_event_name": "PostToolUse"}, profile=None))

    def test_segments(self):
        self.assertEqual(G.command_segments("A=1 sudo git push 2>&1 | tail -3 && echo 'a; b'"),
                         [["git", "push"], ["tail", "-3"], ["echo", "''"]])


def decision(out):
    return None if out is None else out["hookSpecificOutput"]["permissionDecision"]


class ApiWriteTests(EnvIsolated):
    ASKED = [
        "gh api repos/a/b/issues -X POST -f title=x",
        "gh api -X POST repos/a/b/issues",
        "gh api -XPOST repos/a/b",
        "gh api -X=PATCH repos/a/b",
        "gh api --method POST repos/a/b/labels",
        "gh api repos/a/b/labels --method=PUT",
        "gh api repos/a/b/labels/x -X delete",
        "gh api repos/a/b/issues -f title=x",
        "gh api repos/a/b/issues -ftitle=x",
        "gh api repos/a/b/pulls/1/comments -F body=@x",
        "gh api repos/a/b/issues --field title=x",
        "gh api repos/a/b/issues --raw-field=title=x",
        "gh api repos/a/b/issues --input body.json",
        "gh api repos/a/b/issues -f title='a b; gh x'",
        "gh api graphql -f query='mutation { x }'",
        "cd web && gh api repos/a/b/issues -H 'Accept: x' -X POST",
        "echo ok | GH_TOKEN=1 gh api repos/a/b/issues -X POST",
        "gh api \"repos/a/b/issues\" -X POST",                 # quoted endpoint cannot be checked
        "gh api repos/a/b -X 'POST'",                          # quoted method cannot be checked
    ]
    PASSED = [
        "gh api repos/a/b",
        "gh api repos/a/b/pulls --paginate -q '.[].number'",
        "gh api -X GET repos/a/b/search -f q=x",
        "gh api repos/a/b/search --method=get -F q=x",
        "gh api -X HEAD repos/a/b",
        "git commit -m \"gh api -X POST\"",
        "git commit -F - <<'EOF'\nfix: x\n\ngh api repos/a/b -X POST -f title=x\nEOF",
        "echo gh api -X POST repos/a/b",
        "grep -rn 'gh api' docs/",
        "gh pr view 1 --json body",
    ]

    def test_asks(self):
        for cmd in self.ASKED:
            with self.subTest(cmd=cmd):
                out = G.evaluate(bash(cmd), profile=None)
                self.assertEqual(decision(out), "ask")
                self.assertTrue(out["hookSpecificOutput"]["permissionDecisionReason"].startswith("agent-hq guard: "))

    def test_passes(self):
        for cmd in self.PASSED:
            with self.subTest(cmd=cmd):
                self.assertIsNone(G.evaluate(bash(cmd), profile=None))

    def test_reason_names_endpoint_and_method(self):
        r = G.evaluate(bash("gh api repos/a/b/issues -X POST -f title=x"), profile=None)
        text = r["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("POST to repos/a/b/issues", text)
        self.assertIn("api_allow", text)
        r = G.evaluate(bash("gh api 'repos/a/b' -X DELETE"), profile=None)
        self.assertIn("an endpoint in quotes", r["hookSpecificOutput"]["permissionDecisionReason"])

    def test_parse(self):
        self.assertEqual(G.gh_api_write(["gh", "api", "repos/a/b", "-X", "patch"]), ("PATCH", "repos/a/b"))
        self.assertEqual(G.gh_api_write(["gh", "api", "-H", "X: y", "repos/a/b", "-F", "a=1"]),
                         ("POST", "repos/a/b"))
        self.assertIsNone(G.gh_api_write(["gh", "api", "repos/a/b", "-i", "--paginate"]))

    def test_allow_list(self):
        self.assertTrue(G.api_allowed("repos/a/b/issues/1/labels", ["repos/a/b/issues"]))
        self.assertTrue(G.api_allowed("/repos/a/b/issues", ["repos/a/b/issues/"]))
        self.assertFalse(G.api_allowed("repos/a/bc/issues", ["repos/a/b"]))
        self.assertFalse(G.api_allowed(None, ["repos"]))
        self.assertFalse(G.api_allowed("repos/a/b", ["", "  "]))


class WithoutAskTests(EnvIsolated):
    """Codex and OpenCode hooks cannot ask."""

    def test_ask_becomes_a_refusal_with_a_way_out(self):
        cmd = "gh api -X POST repos/a/b/issues"
        out = G.without_ask(G.evaluate(bash(cmd), profile=None), cmd)
        self.assertEqual(decision(out), "deny")
        self.assertIn("AGENT_HQ_ALLOW_API_WRITE=1", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_after_the_owners_yes(self):
        cmd = "AGENT_HQ_ALLOW_API_WRITE=1 gh api -X POST repos/a/b/issues"
        self.assertIsNone(G.without_ask(G.evaluate(bash(cmd), profile=None), cmd))


class GitTestCase(EnvIsolated):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name).resolve()
        cfg = self.dir / "gitconfig"
        cfg.write_text("[init]\n\tdefaultBranch = main\n")
        os.environ.update({"GIT_CONFIG_GLOBAL": str(cfg), "GIT_CONFIG_NOSYSTEM": "1"})

    def tearDown(self):
        self.tmp.cleanup()
        super().tearDown()

    def write_profile(self, text: str = PROFILE) -> Path:
        (self.dir / ".agent-hq").mkdir(exist_ok=True)
        p = self.dir / ".agent-hq" / "profile.toml"
        p.write_text(text)
        return p


class BotRoundTests(GitTestCase):
    def setUp(self):
        super().setUp()
        self.repo = self.dir / "web"
        self.repo.mkdir()
        subprocess.run(["git", "-C", str(self.repo), "init", "-q", "-b", "feature"], check=True)
        subprocess.run(["git", "-C", str(self.repo), "symbolic-ref", "HEAD", "refs/heads/feature"], check=True)

    def set_round(self, n: int):
        subprocess.run(["git", "-C", str(self.repo), "config", "branch.feature.botRound", str(n)], check=True)

    def test_default_cap_without_profile(self):
        self.set_round(3)
        self.assertIsNone(G.evaluate(bash("git push", cwd=str(self.repo))))
        self.set_round(4)
        r = reason(G.evaluate(bash("git push origin feature", cwd=str(self.repo))))
        self.assertIn("round 4", r)
        self.assertIn("cap of 3", r)
        self.assertIn("AGENT_HQ_ALLOW_BOT_ROUND=1", r)

    def test_profile_cap_and_dirs(self):
        self.write_profile()
        self.set_round(3)
        self.assertIn("cap of 2", reason(G.evaluate(bash("git push", cwd=str(self.repo)))))
        self.assertIsNotNone(G.evaluate(bash("git -C web push", cwd=str(self.dir))))
        self.assertIsNotNone(G.evaluate(bash("cd web && git push -u origin HEAD", cwd=str(self.dir))))
        self.assertIsNone(G.evaluate(bash("git status && git log", cwd=str(self.repo))))

    def test_overrides(self):
        self.set_round(9)
        self.assertIsNone(G.evaluate(bash("AGENT_HQ_ALLOW_BOT_ROUND=1 git push", cwd=str(self.repo)), profile=None))
        os.environ["AGENT_HQ_ALLOW_BOT_ROUND"] = "1"
        self.assertIsNone(G.evaluate(bash("git push", cwd=str(self.repo)), profile=None))

    def test_no_counter_or_no_repo(self):
        self.assertIsNone(G.evaluate(bash("git push", cwd=str(self.repo)), profile=None))
        self.assertIsNone(G.evaluate(bash("git push", cwd=str(self.dir)), profile=None))


class ApiAllowProfileTests(GitTestCase):
    def test_profile_allow_list(self):
        self.write_profile(PROFILE + '\n[external_effects]\napi_allow = ["repos/a/b/statuses", "/repos/a/b/check-runs"]\n')
        cwd = str(self.dir)
        self.assertIsNone(G.evaluate(bash("gh api repos/a/b/statuses/abc -f state=success", cwd=cwd)))
        self.assertIsNone(G.evaluate(bash("gh api -X POST repos/a/b/check-runs", cwd=cwd)))
        self.assertEqual(decision(G.evaluate(bash("gh api repos/a/b/issues -f title=x", cwd=cwd))), "ask")
        # one allowed and one other write in the same command still asks
        self.assertEqual(decision(G.evaluate(bash(
            "gh api repos/a/b/statuses/abc -f s=1 && gh api repos/a/b/issues -X POST", cwd=cwd))), "ask")

    def test_without_profile_asks(self):
        self.assertEqual(decision(G.evaluate(bash("gh api -XPOST repos/a/b", cwd=str(self.dir)))), "ask")

    def test_deny_wins_over_ask(self):
        self.assertEqual(decision(G.evaluate(bash("gh api -X POST x && pkill node"), profile=None)), "deny")


class ReadBrakeTests(GitTestCase):
    def setUp(self):
        super().setUp()
        self.write_profile()
        self.big = self.dir / "big.md"
        self.big.write_text("".join(f"line {i}\n" for i in range(50)))
        self.small = self.dir / "small.md"
        self.small.write_text("a\nb\n")
        (self.dir / "image.png").write_bytes(b"\x89PNG" + b"\n" * 100)
        (self.dir / "blob.bin").write_bytes(b"\0" * 10 + b"\n" * 100)

    def ev(self, data):
        return G.evaluate(data)

    def test_read_only_roles_are_braked(self):
        for role in ("reviewer", "agent-hq:reviewer", "Explore", "agent-hq:researcher"):
            with self.subTest(role=role):
                r = reason(self.ev(read(str(self.big), cwd=str(self.dir), agent_type=role)))
                self.assertIn("more than 10 lines", r)
                self.assertIn("offset/limit", r)

    def test_relative_read_resolves_against_cwd(self):
        self.assertIsNotNone(self.ev(read("big.md", cwd=str(self.dir), agent_type="reviewer")))

    def test_exempt_cases(self):
        cwd = str(self.dir)
        cases = [
            read(str(self.big), cwd=cwd),                                     # main session
            read(str(self.big), cwd=cwd, agent_type="agent-hq:implementer"),  # writing role
            read(str(self.big), cwd=cwd, agent_type="reviewer", offset=1, limit=20),
            read(str(self.big), cwd=cwd, agent_type="reviewer", limit=20),
            read(str(self.small), cwd=cwd, agent_type="reviewer"),
            read(str(self.dir / "image.png"), cwd=cwd, agent_type="reviewer"),
            read(str(self.dir / "blob.bin"), cwd=cwd, agent_type="reviewer"),
            read(str(self.dir / "missing.md"), cwd=cwd, agent_type="reviewer"),
            read(str(self.dir / "doc.pdf"), cwd=cwd, agent_type="reviewer"),
        ]
        for data in cases:
            with self.subTest(data=data["tool_input"], agent=data.get("agent_type")):
                self.assertIsNone(self.ev(data))

    def test_cat(self):
        cwd = str(self.dir)
        self.assertIsNotNone(self.ev(bash("cat big.md", cwd=cwd, agent_type="reviewer")))
        (self.dir / "sub").mkdir()
        (self.dir / "sub" / "big.md").write_text(self.big.read_text())
        self.assertIsNotNone(self.ev(bash("cd sub && cat big.md", cwd=cwd, agent_type="reviewer")))
        self.assertIsNone(self.ev(bash("cd sub && cat small.md", cwd=cwd, agent_type="reviewer")))
        self.assertIsNotNone(self.ev(bash("ls; cat small.md big.md", cwd=cwd, agent_type="reviewer")))
        for cmd in ("cat big.md | head -5", "head -50 big.md", "sed -n 1,20p big.md", "cat small.md",
                    "cat > big.md <<'EOF'\nx\nEOF", "AGENT_HQ_ALLOW_FULL_READ=1 cat big.md"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.ev(bash(cmd, cwd=cwd, agent_type="reviewer")))
        self.assertIsNone(self.ev(bash("cat big.md", cwd=cwd)))

    def test_env_override(self):
        os.environ["AGENT_HQ_ALLOW_FULL_READ"] = "1"
        self.assertIsNone(self.ev(read(str(self.big), cwd=str(self.dir), agent_type="reviewer")))

    def test_without_profile_no_brake(self):
        (self.dir / ".agent-hq" / "profile.toml").unlink()
        self.assertIsNone(self.ev(read(str(self.big), cwd=str(self.dir), agent_type="reviewer")))

    def test_invalid_profile_falls_back(self):
        self.write_profile("[project]\nname = 'x'\n")
        self.assertIsNone(self.ev(read(str(self.big), cwd=str(self.dir), agent_type="reviewer")))
        self.assertIsNotNone(self.ev(bash("pkill x", cwd=str(self.dir), agent_type="reviewer")))

    def test_line_counter(self):
        f = self.dir / "exact.txt"
        f.write_text("1\n" * 10)
        self.assertFalse(G.exceeds_lines(f, 10))
        f.write_text("1\n" * 10 + "tail-without-newline")
        self.assertTrue(G.exceeds_lines(f, 10))


class MainTests(GitTestCase):
    def run_hook(self, payload, env=None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(HERE / "guard.py")], input=payload, capture_output=True,
                              text=True, env={**os.environ, **(env or {})}, cwd=str(self.dir))

    def test_deny_json_on_stdout(self):
        res = self.run_hook(json.dumps(bash("pkill node", cwd=str(self.dir))))
        self.assertEqual(res.returncode, 0)
        out = json.loads(res.stdout)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_allow_is_silent(self):
        res = self.run_hook(json.dumps(bash("ls", cwd=str(self.dir))))
        self.assertEqual((res.returncode, res.stdout), (0, ""))

    def test_fails_open_on_garbage(self):
        for payload in ("not json", "[]", ""):
            res = self.run_hook(payload)
            self.assertEqual((res.returncode, res.stdout), (0, ""))

    def test_hooks_json(self):
        cfg = json.loads((HERE / "hooks.json").read_text())
        entry = cfg["hooks"]["PreToolUse"][0]
        self.assertEqual(entry["matcher"], "Bash|Read")
        self.assertEqual(entry["hooks"][0]["command"], "python3")
        self.assertEqual(entry["hooks"][0]["args"], ["${CLAUDE_PLUGIN_ROOT}/hooks/guard.py"])


if __name__ == "__main__":
    unittest.main()
