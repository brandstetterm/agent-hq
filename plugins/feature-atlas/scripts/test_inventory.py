"""Tests for inventory.py: temp project with git repos (one monorepo with two repo keys, one single repo), no network.

Run: python3 -m unittest discover -s plugins/feature-atlas/scripts -p 'test_*.py'
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
INVENTORY = HERE / "inventory.py"
sys.path.insert(0, str(HERE))
import inventory  # noqa: E402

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
atlas_dir = "Atlas"

[[repos]]
key = "web"
path = "mono/apps/web"
base = "main"

[[repos]]
key = "api"
path = "mono/apps/api"
base = "main"

[[repos]]
key = "jobs"
path = "jobs"
base = "main"
"""

AREAS = """\
version = 1

[[areas]]
slug = "billing"
title = "Billing and Invoices"
paths = { web = ["src/billing/"], api = ["app/billing/**"], "*" = ["**/*invoice*"] }

[[areas]]
slug = "accounts"
title = "Accounts"
paths = { web = ["src/accounts/**", "src/nowhere/**"], api = ["app/accounts/*.py"] }

[[areas]]
slug = "platform"
title = "Platform"
[areas.paths]
jobs = ["**"]
"""


def lines(n, prefix="x"):
    return "".join(f"{prefix}{i}\n" for i in range(n))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="inventory-"))
        self.root = self.tmp / "proj"
        (self.root / ".agent-hq").mkdir(parents=True)
        self.profile = self.root / ".agent-hq" / "profile.toml"
        self.profile.write_text(PROFILE)
        self.atlas = self.root / "kb" / "Atlas"
        self.atlas.mkdir(parents=True)
        (self.atlas / "atlas-areas.toml").write_text(AREAS)
        (self.atlas / "Feature Atlas.md").write_text("---\ntype: index\ncommits: {}   # baseline: commit per repo key, e.g. {web: \"abc1234\"}\n---\n# Feature Atlas\n")
        self.mono = self.make_repo("mono", {
            "apps/web/src/billing/Invoice.tsx": lines(30),
            "apps/web/src/billing/cart.ts": lines(10),
            "apps/web/src/billing/cart.test.ts": lines(50),
            "apps/web/src/accounts/login.ts": lines(20),
            "apps/web/src/shared/invoiceFormat.ts": lines(5),
            "apps/web/src/misc/util.ts": lines(7),
            "apps/web/src/__tests__/a.ts": lines(9),
            "apps/web/node_modules/lib/index.js": lines(9),
            "apps/web/.storybook/main.ts": lines(9),
            "apps/web/README.md": lines(9),
            "apps/web/public/logo.png": "\0\1\2",
            "apps/web/public/fake.js": "\0binary",
            "apps/api/app/billing/service.py": lines(40),
            "apps/api/app/billing/sub/deep.py": lines(5),
            "apps/api/app/accounts/users.py": lines(25),
            "apps/api/app/accounts/sub/nested.py": lines(3),
            "apps/api/tests/test_users.py": lines(30),
            "apps/api/app/conftest.py": lines(3),
            "other/tool.py": lines(99),
        })
        self.jobs = self.make_repo("jobs", {"run.py": lines(12), "worker/queue.go": lines(8), "worker/queue_test.go": lines(4)})

    def tearDown(self):
        for repo in (self.mono, self.jobs):
            subprocess.run(["git", "-C", str(repo), "worktree", "prune"], capture_output=True)
        shutil.rmtree(self.tmp, ignore_errors=True)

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

    def commit(self, repo, path, text):
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(text)
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-q", "-m", "change")
        return self.git(repo, "rev-parse", "HEAD")

    def run_inv(self, *args, ok=True):
        r = subprocess.run([sys.executable, str(INVENTORY), "--profile", str(self.profile), *args],
                           capture_output=True, text=True, cwd=str(self.tmp))
        if ok:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    @property
    def work(self):
        return self.root / ".agent-hq" / "atlas-build"

    def part(self, pid):
        return [ln.split("\t") for ln in (self.work / "parts" / f"{pid}.txt").read_text().splitlines()]

    def manifest(self):
        return json.loads((self.work / "manifest.json").read_text())


class GlobTest(unittest.TestCase):
    def test_glob_semantics(self):
        g = inventory.glob_re
        self.assertTrue(g("src/billing/").match("src/billing/a/b.ts"))
        self.assertTrue(g("src/billing").match("src/billing/x.ts"))
        self.assertFalse(g("src/billing").match("src/billing2/x.ts"))
        self.assertTrue(g("app/*.py").match("app/a.py"))
        self.assertFalse(g("app/*.py").match("app/sub/a.py"))
        self.assertTrue(g("**/*invoice*").match("invoice.ts"))
        self.assertTrue(g("**/*invoice*").match("a/b/my_invoice.py"))
        self.assertTrue(g("./src/**").match("src/x/y.ts"))
        self.assertTrue(g("**").match("any/thing.go"))
        self.assertTrue(g("a?c.py").match("abc.py"))

    def test_test_detection(self):
        for p in ("src/__tests__/a.ts", "tests/x.py", "a/b.spec.tsx", "x.stories.tsx", "pkg/test_a.py",
                  "pkg/a_test.go", "app/conftest.py", "src/FooTest.java", "e2e/login.ts"):
            self.assertTrue(inventory.is_test(p), p)
        for p in ("src/latest.ts", "src/contest/a.py", "src/testimonials.ts"):
            self.assertFalse(inventory.is_test(p), p)

    def test_cut_respects_cap_and_merges_small_tail(self):
        items = [(f"f{i}", 40) for i in range(5)]
        self.assertEqual([len(p) for p in inventory.cut(items, 100)], [2, 2, 1])  # tail 40 >= cap/4 stays
        items = [("a", 60), ("b", 30), ("c", 10)]
        self.assertEqual([len(p) for p in inventory.cut(items, 100)], [3])
        items = [("a", 90), ("b", 20)]
        self.assertEqual([len(p) for p in inventory.cut(items, 100)], [2])  # 20 < 25, joined: 110 <= 125
        self.assertEqual([len(p) for p in inventory.cut([("big", 500), ("s", 10)], 100)], [1, 1])


class PlanTest(Base):
    def test_assigns_every_source_file_once_and_reports_the_rest(self):
        out = self.run_inv("plan").stdout
        m = self.manifest()
        by = {a["slug"]: a for a in m["areas"]}
        self.assertEqual([a["slug"] for a in m["areas"]], ["billing", "accounts", "platform"])
        billing = sorted(r[1] for p in by["billing"]["parts"] for r in self.part(p["id"]))
        self.assertEqual(billing, ["api:app/billing/service.py", "api:app/billing/sub/deep.py",
                                   "web:src/billing/Invoice.tsx", "web:src/billing/cart.ts",
                                   "web:src/shared/invoiceFormat.ts"])  # "*" key: any repo
        accounts = sorted(r[1] for p in by["accounts"]["parts"] for r in self.part(p["id"]))
        self.assertEqual(accounts, ["api:app/accounts/users.py", "web:src/accounts/login.ts"])
        platform = sorted(r[1] for p in by["platform"]["parts"] for r in self.part(p["id"]))
        self.assertEqual(platform, ["jobs:run.py", "jobs:worker/queue.go"])
        self.assertEqual(self.part("billing--web-01")[0], ["30", "web:src/billing/Invoice.tsx"])
        unassigned = (self.work / "unassigned.txt").read_text()
        self.assertIn("web:src/misc/util.ts", unassigned)
        self.assertIn("api:app/accounts/sub/nested.py", unassigned)
        self.assertNotIn("other/tool.py", unassigned)  # outside every repo key's folder
        for gone in ("cart.test.ts", "__tests__", "node_modules", ".storybook", "README.md", "logo.png",
                     "fake.js", "test_users.py", "conftest.py", "queue_test.go"):
            self.assertNotIn(gone, json.dumps(m) + unassigned + "".join(
                p.read_text() for p in (self.work / "parts").glob("*.txt")), gone)
        self.assertEqual(m["unassigned"], {"files": 2, "lines": 10})
        self.assertEqual(m["dropped"]["binary"], 1)
        self.assertIn("accounts web: src/nowhere/**", m["unused_patterns"])
        self.assertIn("UNASSIGNED 2 files", out)
        self.assertIn("COST all areas:", out)
        self.assertIn("3 authors + 3 verifiers", out)
        self.assertEqual((self.work / ".gitignore").read_text().splitlines()[-1], "*")

    def test_cap_cuts_parts_per_repo_key(self):
        self.run_inv("plan", "--cap", "25")
        parts = {p["id"]: p for a in self.manifest()["areas"] for p in a["parts"]}
        self.assertIn("billing--web-01", parts)
        self.assertIn("billing--web-02", parts)
        self.assertIn("billing--api-01", parts)
        for p in parts.values():
            self.assertTrue(p["lines"] <= 25 * 1.25 or p["files"] == 1, p)
        self.assertEqual(self.manifest()["cap"], 25)

    def test_clean_checkout_is_read_in_place_and_shared_root_is_pinned_once(self):
        self.run_inv("plan")
        pinned = json.loads((self.work / "pinned.json").read_text())
        self.assertEqual(pinned["repos"]["web"]["mode"], "checkout")
        self.assertEqual(pinned["repos"]["web"]["source"], str((self.mono / "apps" / "web").resolve()))
        self.assertEqual(pinned["repos"]["web"]["commit"], pinned["repos"]["api"]["commit"])
        self.assertEqual(pinned["worktrees"], [])

    def test_dirty_or_moved_checkout_gets_a_worktree_and_rerun_keeps_the_pin(self):
        first = self.git(self.mono, "rev-parse", "HEAD")
        (self.mono / "apps" / "web" / "src" / "billing" / "cart.ts").write_text("edited\n")
        self.run_inv("plan")
        pinned = json.loads((self.work / "pinned.json").read_text())
        web = pinned["repos"]["web"]
        self.assertEqual(web["mode"], "worktree")
        self.assertEqual(pinned["repos"]["api"]["tree"], web["tree"])  # one worktree per checkout and commit
        self.assertEqual(len(pinned["worktrees"]), 1)
        self.assertEqual(self.git(Path(web["tree"]), "rev-parse", "HEAD"), first)
        self.assertEqual(self.part("billing--web-01")[1], ["10", "web:src/billing/cart.ts"])  # committed content
        self.git(self.mono, "checkout", "--", ".")
        self.commit(self.mono, "apps/web/src/billing/new.ts", lines(3))
        self.run_inv("plan")
        self.assertEqual(json.loads((self.work / "pinned.json").read_text())["repos"]["web"]["commit"], first)
        self.assertNotIn("new.ts", (self.work / "parts" / "billing--web-01.txt").read_text())
        r = self.run_inv("plan", "--commit", "web=HEAD", ok=False)
        self.assertIn("--repin", r.stdout + r.stderr)
        self.run_inv("plan", "--repin")
        self.assertIn("new.ts", (self.work / "parts" / "billing--web-01.txt").read_text())
        out = self.run_inv("clean").stdout
        self.assertIn("removed", out)
        self.assertFalse(Path(web["tree"]).exists())

    def test_forced_worktree_and_explicit_commit(self):
        first = self.git(self.jobs, "rev-parse", "HEAD")
        self.commit(self.jobs, "later.py", lines(2))
        self.run_inv("plan", "--worktree", "--commit", f"jobs={first}")
        pinned = json.loads((self.work / "pinned.json").read_text())
        self.assertEqual(pinned["repos"]["jobs"]["commit"], first)
        self.assertEqual(pinned["repos"]["web"]["mode"], "worktree")
        self.assertNotIn("later.py", (self.work / "parts" / "platform--jobs-01.txt").read_text())

    def test_areas_file_errors(self):
        (self.atlas / "atlas-areas.toml").write_text(
            '[[areas]]\nslug = "Bad Slug"\npaths = { web = ["**"] }\n'
            '[[areas]]\nslug = "x"\npaths = { nope = ["**"] }\n[[areas]]\nslug = "x"\npaths = { web = ["**"] }\n')
        err = self.run_inv("plan", ok=False)
        text = err.stdout + err.stderr
        self.assertIn("Bad Slug", text)
        self.assertIn("unknown repo key 'nope'", text)
        self.assertIn("duplicate slug 'x'", text)
        (self.atlas / "atlas-areas.toml").unlink()
        self.assertIn("areas file missing", self.run_inv("plan", ok=False).stderr)

    def test_inventory_settings_from_areas_file(self):
        (self.atlas / "atlas-areas.toml").write_text(
            '[inventory]\ncap = 1000\nextra_extensions = ["md"]\nexclude = ["src/misc/**"]\n\n' + AREAS)
        self.run_inv("plan")
        m = self.manifest()
        self.assertEqual(m["cap"], 1000)
        unassigned = (self.work / "unassigned.txt").read_text()
        self.assertIn("web:README.md", unassigned)
        self.assertNotIn("util.ts", unassigned)


class ProgressTest(Base):
    def test_cost_status_and_baseline(self):
        self.run_inv("plan")
        out = self.run_inv("cost", "billing").stdout
        self.assertIn("COST billing: 90 lines in 2 parts -> 2 readers + 1 authors + 1 verifiers = 4 agents", out)
        self.assertIn("unknown area", self.run_inv("cost", "nope", ok=False).stderr)
        out = self.run_inv("status", "billing").stdout
        self.assertIn("parts 0/2", out)
        self.assertIn("next: read billing--web-01, billing--api-01", out)
        notes = self.work / "notes" / "billing"
        notes.mkdir(parents=True)
        (notes / "billing--web-01.md").write_text("# billing--web-01\n## File ledger\n")
        (notes / "billing--api-01.md").write_text("# billing--api-01\n## Capabilities\n")
        self.assertIn("parts 1/2", self.run_inv("status", "billing").stdout)
        (notes / "billing--api-01.md").write_text("# billing--api-01\n## File ledger\n")
        self.assertIn("next: author", self.run_inv("status", "billing").stdout)
        res = self.work / "areas" / "billing"
        res.mkdir(parents=True)
        (res / "author.json").write_text(json.dumps({"cards": [{"title": "A"}, {"title": "B"}]}))
        self.assertIn("cards 2  -> next: verify", self.run_inv("status", "billing").stdout)
        (res / "verify-1.json").write_text(json.dumps({"date": "2026-02-03", "cards": [
            {"title": "A", "path": "Billing and Invoices/A.md", "claims_checked": 12, "claims_wrong": 1,
             "claims_fixed": 1, "status": "verified"}],
            "findings": ["[A](<Billing and Invoices/A.md>): dead branch `web:src/billing/cart.ts:3`"]}))
        self.assertIn("next: verify (1 of 2 cards left)", self.run_inv("status", "billing").stdout)
        (res / "verify-2.json").write_text(json.dumps({"cards": [
            {"title": "B", "claims_checked": 8, "claims_wrong": 1, "status": "draft"}]}))
        out = self.run_inv("status").stdout
        self.assertIn("verified 20 claims, 2 wrong (10.0 %)", out)
        self.assertIn("next: done", out)
        findings = self.atlas / "Feature Atlas - Findings.md"
        self.assertIn("missing", self.run_inv("findings", "billing", ok=False).stderr)
        findings.write_text("# Feature Atlas - Findings\n\nIntro.\n")
        self.run_inv("findings", "billing")
        self.run_inv("findings", "billing")  # rerun replaces the section
        text = findings.read_text()
        self.assertEqual(text.count("## Billing and Invoices"), 1)
        self.assertIn("Verified 2026-02-03 at web ", text)
        self.assertIn("2 cards, 20 claims checked, 2 wrong (10.0 %).", text)
        self.assertIn("| [A](<Billing and Invoices/A.md>) | 12 | 1 | 1 | verified |", text)
        self.assertIn("| B | 8 | 1 | 0 | draft |", text)
        self.assertIn("- [A](<Billing and Invoices/A.md>): dead branch", text)
        self.assertTrue(text.startswith("# Feature Atlas - Findings\n\nIntro.\n\n<!-- atlas-build:billing:start -->"))
        self.assertIn("no verifier results", self.run_inv("findings", "accounts", ok=False).stderr)
        self.assertIn("accounts", out)
        (notes / "billing--web-07.md").write_text("old\n")
        self.assertIn("not in the manifest", self.run_inv("status").stdout)

        self.run_inv("baseline")
        entry = (self.atlas / "Feature Atlas.md").read_text()
        short = self.git(self.mono, "rev-parse", "--short", "HEAD")
        self.assertIn(f'commits: {{web: "{short}", api: "{short}", jobs: "', entry)
        self.assertIn("already set", self.run_inv("baseline").stdout)
        self.assertIn("baseline commits", self.run_inv("baseline", "--force").stdout)


if __name__ == "__main__":
    unittest.main()
