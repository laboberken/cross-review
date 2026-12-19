"""Acceptance scenario 8: scratch inputs are physically isolated from oracles."""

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
import live_baseline  # noqa: E402
import runner  # noqa: E402


class IsolationTests(unittest.TestCase):
    def test_scratch_contains_only_allowed_inputs_and_the_requested_two_object_diff(self):
        case_dir = EVALUATION / "cases" / "money-rounding"
        with tempfile.TemporaryDirectory(prefix="cr-isolated-") as temp:
            destination = Path(temp) / "repo"
            scratch = runner.materialize_case(case_dir, destination)

            self.assertFalse(case_dir.resolve() == scratch.path or case_dir.resolve() in scratch.path.parents)
            visible = {
                path.relative_to(scratch.path).as_posix()
                for path in scratch.path.rglob("*")
                if path.is_file() and ".git" not in path.relative_to(scratch.path).parts
            }
            self.assertEqual({"billing.py", "spec.md"}, visible)
            self.assertEqual(
                ["billing.py", "spec.md"], sorted(scratch.case["allowed_inputs"]),
            )
            for relative in visible:
                content = (scratch.path / relative).read_text(encoding="utf-8")
                self.assertNotIn("money-rounding-1", content)
                self.assertNotIn("Round every positive fractional cent up with math.ceil", content)
                self.assertNotIn("state-transition", content)
            for forbidden in ("validate.py", "oracle.json", "case.json", "expected_fix"):
                self.assertNotIn(forbidden, visible)

            base = subprocess.run(
                ("git", "show", f"{scratch.base_commit}:billing.py"), cwd=scratch.path,
                check=True, capture_output=True, text=True,
            ).stdout
            self.assertIn("math.ceil", base)
            self.assertIn("round(total_cents)", (scratch.path / "billing.py").read_text(encoding="utf-8"))

            tree_type = subprocess.run(
                ("git", "cat-file", "-t", scratch.snapshot), cwd=scratch.path,
                check=True, capture_output=True, text=True,
            ).stdout.strip()
            self.assertEqual("tree", tree_type)
            self.assertNotEqual(scratch.base_commit, scratch.snapshot)
            diff = subprocess.run(
                ("git", "diff", scratch.base_commit, scratch.snapshot), cwd=scratch.path,
                check=True, capture_output=True, text=True,
            ).stdout
            self.assertIn("-    return math.ceil(total_cents)", diff)
            self.assertIn("+    return round(total_cents)", diff)
            self.assertNotIn("validate.py", diff)
            self.assertNotIn("Round every positive fractional cent up with math.ceil", diff)

            # The hidden executable validation runs on the evaluation side, not
            # in the scratch repo and never becomes visible to the reviewer.
            validation = runner.run_validation(case_dir)
            self.assertNotEqual(0, validation.returncode, validation.stdout)
            self.assertFalse((scratch.path / "validate.py").exists())

            assignment = {"axis": "correctness", "lens": "skeptic"}
            packet = live_baseline.build_packet(
                scratch.case, scratch.base_commit, scratch.snapshot, assignment,
            )
            self.assertIn(
                f"git diff {scratch.base_commit} {scratch.snapshot}", packet,
            )
            self.assertIn("git diff <BASE> <SNAP>", packet)
            self.assertNotIn("git diff <base>", packet)
            self.assertNotIn("validate.py", packet)
            self.assertNotIn(
                "Round every positive fractional cent up with math.ceil", packet,
            )

    def test_hidden_validation_is_executable_for_every_case_without_entering_scratch(self):
        for case in corpus.load_cases(EVALUATION / "cases"):
            with self.subTest(case=case["id"]):
                case_dir = EVALUATION / "cases" / case["id"]
                oracle_text = (case_dir / "oracle.json").read_text(encoding="utf-8")
                self.assertNotIn("validate.py", case["allowed_inputs"])
                validation = runner.run_validation(case_dir)
                if case["kind"] == "defective":
                    self.assertNotEqual(0, validation.returncode, validation.stdout)
                else:
                    self.assertEqual(0, validation.returncode, validation.stderr)
                with tempfile.TemporaryDirectory(prefix="cr-isolated-all-") as temp:
                    scratch = runner.materialize_case(case_dir, Path(temp) / "repo")
                    visible = {
                        path.relative_to(scratch.path).as_posix()
                        for path in scratch.path.rglob("*")
                        if path.is_file() and ".git" not in path.relative_to(scratch.path).parts
                    }
                    self.assertNotIn("validate.py", visible)
                    self.assertNotIn("oracle.json", visible)
                    self.assertNotIn("case.json", visible)
                    json_text = json.dumps(scratch.case)
                    self.assertNotIn("expected_fix", json_text)
                    for expected in json.loads(oracle_text)["findings"]:
                        self.assertNotIn(expected["expected_fix"], "\n".join(
                            (scratch.path / relative).read_text(encoding="utf-8")
                            for relative in visible
                        ))

    def test_case_directory_cannot_be_used_as_its_own_scratch_repo(self):
        case_dir = EVALUATION / "cases" / "money-rounding"
        with self.assertRaisesRegex(ValueError, "outside"):
            runner.materialize_case(case_dir, case_dir / "scratch")


if __name__ == "__main__":
    unittest.main(verbosity=2)
