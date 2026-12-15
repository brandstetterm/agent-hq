"""Tests for gates.py. Run: python3 -m unittest discover -s scripts"""
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gates  # noqa: E402
import hq  # noqa: E402
import profile as P  # noqa: E402
from _fixture import Project, call, commit, gate, sh  # noqa: E402


class Run(Project):
    def test_placeholders_note_and_record(self):
        self.profile(gate("printf '::gate %s\\n' {changed}; test {base} = $(git rev-parse main) && test -d {project}/.agent-hq",
                          files=["src/**/*.ts"]))
        rc, out = self.gates()
        self.assertEqual(rc, 0, out)
        self.assertIn("✓ mine src/a b.ts", out)
        self.assertEqual(gates.verdict(self.wt, False), (True, "gates green for HEAD"))
        self.assertFalse(gates.verdict(self.wt, True)[0])

    def test_red_names_who_fixes_it_and_blocks(self):
        self.profile(gate("echo too bad; exit 1", on_fail="test-writer"))
        rc, out = self.gates()
        self.assertEqual(rc, 1)
        self.assertIn("too bad", out)
        self.assertIn("give this output to test-writer", out)
        self.assertEqual(gates.verdict(self.wt, False), (False, "gates red for HEAD (mine)"))

    def test_report_mode_shows_but_never_blocks(self):
        self.profile(gate("echo '::gate 80 %'; echo line; exit 1", mode="report"))
        rc, out = self.gates()
        self.assertEqual(rc, 0)
        self.assertIn("! mine 80 %", out)
        self.assertTrue(gates.verdict(self.wt, False)[0])
        (run,) = gates.runs_of(self.prof, self.wt.name)
        self.assertEqual([run["results"][0][k] for k in ("status", "note", "tail")], ["warn", "80 %", "line"])
        log = json.loads((self.root / ".agent-hq/.state/gate-results.jsonl").read_text())
        self.assertEqual((log["gate"], log["status"]), ("mine", "warn"))

    def test_handoff_gate_runs_only_then(self):
        self.profile(gate("true", when="handoff"))
        self.assertNotIn("mine", self.gates()[1])
        self.assertTrue(gates.verdict(self.wt, False)[0])
        self.assertIn("mine", self.gates("--handoff")[1])
        self.assertTrue(gates.verdict(self.wt, True)[0])

    def test_new_commit_new_or_changed_gate_need_a_new_run(self):
        self.profile(gate("true"))
        self.gates()
        self.profile(gate("true "))
        self.assertIn("new or changed since the record: mine", gates.verdict(self.wt, False)[1])
        self.profile(gate("true"), gate("true", name="more"))
        self.assertIn("new or changed since the record: more", gates.verdict(self.wt, False)[1])
        self.profile(gate("true"), gate("true", name="more", mode="report"))
        self.assertTrue(gates.verdict(self.wt, False)[0])
        commit(self.wt, "later")
        self.assertIn("gate record is for", gates.verdict(self.wt, False)[1])
        self.assertTrue(gates.runs_of(self.prof, self.wt.name)[0]["stale"])

    def test_without_matching_files_the_command_does_not_run(self):
        self.profile(gate("exit 1", files=["**/*.py"]))
        rc, out = self.gates()
        self.assertEqual((rc, "no matching files" in out), (0, True))
        sh(self.wt, "git", "rm", "-q", "src/a b.ts", "readme.md", "src/old.ts")
        commit(self.wt, "only deletions")
        self.profile(gate("exit 1 {changed}"), gate("true", name="always"))
        rc, out = self.gates()
        self.assertEqual(rc, 0, out)

    def test_only_tries_a_gate_without_a_record(self):
        self.profile(gate("exit 1", mode="report", when="handoff"))
        self.assertEqual(self.gates("--only", "mine")[0], 1)
        self.assertFalse(gates.record_path(self.wt).exists())
        rc, out = self.gates("--only", "nope")
        self.assertEqual((rc, "gates here: mine" in out), (2, True))

    def test_timeout_stops_everything_it_started(self):
        self.profile(gate("sleep 30 & sleep 30", timeout=1))
        began = time.time()
        rc, out = self.gates()
        self.assertEqual((rc, "timeout" in out), (1, True))
        self.assertLess(time.time() - began, 10)

    def test_refuses_what_it_cannot_judge(self):
        self.profile(gate("true"))
        (self.wt / "src/a b.ts").write_text("2\n")
        self.assertEqual(self.gates()[0], 2)
        commit(self.wt)
        self.profile(gate("echo x >> readme.md"))
        rc, out = self.gates()
        self.assertEqual((rc, "changed while the gates ran" in out), (2, True))
        self.assertFalse(gates.record_path(self.wt).exists())
        sh(self.wt, "git", "checkout", "-q", "readme.md")
        self.assertEqual(self.gates("--base", "nope")[0], 2)

    def test_untracked_files_are_named(self):
        self.profile(gate("true"))
        (self.wt / "forgot.ts").write_text("1\n")
        self.assertIn("forgot.ts", self.gates()[1])

    def test_without_gates_nothing_is_demanded(self):
        rc, out = self.gates()
        self.assertEqual((rc, "stack skills' section Gates" in out), (0, True))
        commit(self.wt, "later")
        self.assertTrue(gates.verdict(self.wt, True)[0])


class Profiles(Project):
    def test_a_worktree_with_its_own_profile_copy_uses_the_main_one(self):
        """`.agent-hq/` tracked in the product repo: the worktree's copy must not govern its own gates."""
        self.REPOS = '[[repos]]\nkey = "web"\npath = "."\n'
        repo = self.root
        sh(repo, "git", "init", "-q", "-b", "main")
        (repo / ".gitignore").write_text(".worktrees/\nweb/\n")
        self.profile(gate("true"))
        commit(repo)
        wt = repo / ".worktrees" / "B-901-wp01"
        sh(repo, "git", "worktree", "add", "-q", "-b", "feat/y", wt)
        (wt / ".agent-hq/profile.toml").write_text('[project]\nname = "x"\nowner = "x"\n[work]\nroot = "n"\n')
        prof = gates.profile_for(wt)
        self.assertEqual(prof.project_root, repo)
        self.assertEqual([j["name"] for j in gates.jobs_for(prof, wt, None, True)], ["mine"])
        self.assertEqual(gates.profile_for(wt / ".agent-hq").project_root, repo)
        os.chdir(wt)  # hq.py and loop.py too: notes and state belong to the main checkout
        self.assertEqual(hq.make_ctx(None, None).profile.project_root, repo)
        self.assertEqual(P.load().project_root, repo)

    def test_state_stays_out_of_git(self):
        self.prof.state_path("gates", "x.json")
        self.assertEqual((self.root / ".agent-hq/.state/.gitignore").read_text(), "*\n")

    def test_monorepo_each_entry_gets_its_files_in_its_folder(self):
        self.REPOS = "".join(f'[[repos]]\nkey = "{k}"\npath = "web{p}"\n' for k, p in (("root", ""), ("app", "/apps/app"), ("api", "/apps/api")))
        for f in ("apps/app/a.ts", "apps/app/b.py", "top.ts"):
            (self.wt / f).parent.mkdir(parents=True, exist_ok=True)
            (self.wt / f).write_text("1\n")
        (self.web / "apps/app").mkdir(parents=True)
        (self.web / "apps/api").mkdir(parents=True)
        commit(self.wt)
        self.profile(gate("printf '::gate %s\\n' \"$(basename $PWD)\" {changed}", files=["**/*.ts"]),
                     gate("true", name="py", repo="app", files=["**/*.py"]))
        rc, out = self.gates()
        self.assertEqual(rc, 0, out)
        self.assertIn("✓ mine:app a.ts", out)
        self.assertIn("✓ mine:root top.ts", out)
        self.assertIn("✓ py:app", out)
        self.assertNotIn(":api", out)
        self.assertTrue(gates.verdict(self.wt, False)[0])

    def test_config_mistakes_are_named(self):
        for block, word in ((gate("true", wen="wp"), "unknown key wen"), (gate("true", mode="soft"), "block, report"),
                            (gate("true", timeout="5"), "timeout must be"), (gate("true", repo="nope"), "no [[repos]] key"),
                            (gate("true") + gate("false"), "exists twice"), (gate("true", name="A b"), "kebab-case"),
                            (gate(""), "missing required key run"), ('[loop]\nenforce = "hard"\n', "enforce must be"),
                            ('[[review_bots]]\nname = "x"\n', "needs login or ignore"),
                            ('[[review_bots]]\nname = "x"\nignore = "("\n', "no valid pattern")):
            self.profile(block)
            rc, out = self.gates()
            self.assertEqual((rc, word in out), (2, True), (block, out))
        self.REPOS += '[[repos]]\nkey = "api"\npath = "api"\n'
        self.profile(gate("true", repo="web"), gate("true", repo="api"))
        self.assertEqual(self.gates()[0], 0)

    def test_globs(self):
        files = ["src/a.ts", "src/x/a.tsx", "src/x/a.test.tsx", "lib/a.ts", "src/app/[id]/p.ts"]
        self.assertEqual(gates.matching(files, ["{src,app}/**/*.{ts,tsx}", "!**/*.test.{ts,tsx}"]),
                         ["src/a.ts", "src/x/a.tsx", "src/app/[id]/p.ts"])
        self.assertEqual(gates.matching(files, ["src/*.ts"]), ["src/a.ts"])
        self.assertEqual(gates.matching(files, []), files)


class Detect(Project):
    def names(self, files, top=None):
        folder = self.root / "new" / (top or "")
        for f, text in files.items():
            (self.root / "new" / f).parent.mkdir(parents=True, exist_ok=True)
            (self.root / "new" / f).write_text(text)
        return {g["name"]: g["run"] for g in gates.detect(folder, self.root / "new")}

    def test_typescript_member_of_a_pnpm_workspace(self):
        got = self.names({"pnpm-lock.yaml": "", "package.json": '{"devDependencies": {"eslint": "9", "prettier": "3"}}',
                          "apps/a/package.json": '{"devDependencies": {"vitest": "3"}}', "apps/a/tsconfig.json": "{}"}, "apps/a")
        self.assertEqual(list(got), ["types", "eslint", "format", "tests"])
        self.assertTrue(all(r.startswith("pnpm exec ") for r in got.values()))
        self.assertIn("vitest related --run", got["tests"])

    def test_python_with_uv(self):
        got = self.names({"uv.lock": "", "pyproject.toml": '[dependency-groups]\ndev = ["ruff>=0.5", "pytest-cov", "pytest"]\n'})
        self.assertEqual(got, {"ruff": "uv run ruff check {changed}", "format": "uv run ruff format --check {changed}",
                               "tests": "uv run pytest -q {changed}"})

    def test_output_is_valid_profile_toml_and_skips_what_exists(self):
        (self.web / "go.mod").write_text("module x\n")
        self.profile(gate("go vet ./...", name="vet"))
        out = call(gates.main, "detect", "--repo", "web")[1]
        self.assertNotIn('"vet"', out)
        self.profile(out)
        self.assertEqual([g["name"] for g in gates.profile_for(self.wt).data["gates"]], ["gofmt", "tests"])


if __name__ == "__main__":
    unittest.main()
