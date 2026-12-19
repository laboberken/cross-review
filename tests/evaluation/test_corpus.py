"""Deterministic corpus checks; never invoke a model CLI."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
EVALUATION = ROOT / "evaluation"
sys.path.insert(0, str(EVALUATION))

import corpus  # noqa: E402
import runner  # noqa: E402


class CorpusTests(unittest.TestCase):
    def test_twelve_independent_cases_have_executable_validation_and_frozen_oracles(self):
        cases = corpus.load_cases(EVALUATION / "cases")

        self.assertEqual(12, len(cases))
        self.assertEqual(8, sum(case["kind"] == "defective" for case in cases))
        self.assertEqual(2, sum(case["kind"] == "clean" for case in cases))
        self.assertEqual(2, sum(case["kind"] == "trap" for case in cases))
        self.assertEqual(12, len({case["id"] for case in cases}))
        self.assertTrue({"money", "state transitions", "spec omissions", "out-of-scope changes"}
                        <= {topic for case in cases for topic in case["topics"]})

        for case in cases:
            with self.subTest(case=case["id"]):
                case_dir = EVALUATION / "cases" / case["id"]
                oracle_path = case_dir / "oracle.json"
                oracle = json.loads(oracle_path.read_text(encoding="utf-8"))
                self.assertIs(oracle["frozen"], True)
                self.assertEqual(case["id"], oracle["case_id"])
                self.assertEqual(case["kind"] != "defective", not oracle["findings"])
                self.assertTrue(case["allowed_inputs"])
                for tree in ("base", "changed"):
                    self.assertTrue((case_dir / tree).is_dir())
                def tree_bytes(tree):
                    return {
                        path.relative_to(case_dir / tree).as_posix(): path.read_bytes()
                        for path in (case_dir / tree).rglob("*") if path.is_file()
                    }

                self.assertNotEqual(tree_bytes("base"), tree_bytes("changed"))

                with tempfile.TemporaryDirectory(prefix="cr-corpus-test-") as temp:
                    scratch = runner.materialize_case(case_dir, Path(temp) / "scratch")
                    diff = subprocess.run(
                        ("git", "diff", "--name-only", scratch.base_commit, scratch.snapshot),
                        cwd=scratch.path, capture_output=True, text=True, check=True,
                    ).stdout.splitlines()
                    self.assertTrue(diff)
                    validation = runner.run_validation(case_dir)
                    if case["kind"] == "defective":
                        self.assertNotEqual(0, validation.returncode, validation.stdout)
                    else:
                        self.assertEqual(0, validation.returncode, validation.stderr)
                self.assertNotIn("validate.py", case["allowed_inputs"])
                for expected in oracle["findings"]:
                    self.assertIn("expected_fix", expected)
                    self.assertTrue(expected["expected_fix"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
