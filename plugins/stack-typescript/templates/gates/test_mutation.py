"""Tests for mutation.py. Run: python3 -m unittest discover -s plugins/stack-typescript/templates/gates"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mutation as gm  # noqa: E402


def mutant(status, line=1):
    return {"status": status, "mutatorName": "M", "replacement": "x", "location": {"start": {"line": line}}}


class Mutation(unittest.TestCase):
    def judge(self, **n):
        ms = [mutant(s) for s, k in n.items() for _ in range(k)]
        return gm.judge({"files": {"a.ts": {"source": "code();", "mutants": ms}}}, 90, 20, 2)

    def test_percentage_from_twenty_mutants_on(self):
        self.assertEqual(self.judge(Killed=27, Survived=4)[:2], (False, "87 % (27/31)"))
        self.assertTrue(self.judge(Killed=35, Timeout=2, Survived=4, Ignored=9)[0])

    def test_few_mutants_may_miss_two(self):
        self.assertEqual(self.judge(Killed=3, Survived=2)[:2], (True, "60 % (3/5), below 20 mutants 2 may survive"))
        self.assertFalse(self.judge(Killed=10, Survived=2, NoCoverage=1)[0])
        self.assertEqual(self.judge(Ignored=3), (True, "nothing to mutate", []))

    def test_survivors_name_the_place(self):
        (line,) = self.judge(NoCoverage=1)[2]
        self.assertIn("a.ts:1 M: code();", line)
        self.assertIn("no test runs this line", line)

    def test_ranges(self):
        d = "--- a/x.ts\n+++ b/x.ts\n@@ -1,2 +1,3 @@\n+a\n@@ -9 +10 @@ f\n+b\n@@ -20,2 +20,0 @@\n-c\n--- a/y.ts\n+++ /dev/null\n@@ -1 +1 @@\n"
        self.assertEqual(gm.ranges(d), [("x.ts", 1, 3), ("x.ts", 10, 10)])
        self.assertEqual(gm.safe("app/[id]/(x)/a.ts"), "app/?id?/?x?/a.ts")

    def test_tests_runner_and_config_of_a_repo(self):
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            for f in ("src/a.ts", "src/a.test.ts", "src/a.x.spec.tsx", "src/__tests__/a.test.ts", "tests/unit/src/a.test.ts", "src/ab.test.ts"):
                Path(f).parent.mkdir(parents=True, exist_ok=True)
                Path(f).write_text("")
            self.assertEqual(gm.tests_for(["src/a.ts"], ["e2e/z.test.ts", "src/new.test.ts"]),
                             ["src/__tests__/a.test.ts", "src/a.test.ts", "src/a.x.spec.tsx", "src/new.test.ts", "tests/unit/src/a.test.ts"])
            Path("yarn.lock").write_text("")
            self.assertEqual(gm.runner(), ["yarn"])
            self.assertEqual(gm.stryker_config(), "{}")
            Path("stryker.config.json").write_text('{"testRunner": "jest"}')
            self.assertEqual(gm.stryker_config(), '{"testRunner": "jest"}')
            os.chdir(here)


if __name__ == "__main__":
    unittest.main()
