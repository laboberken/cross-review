"""Acceptance scenario 8: scratch inputs are physically isolated from oracles."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
EVALUATION = ROOT / "evaluation"
sys.path.insert(0, str(EVALUATION))

import runner  # noqa: E402


class IsolationTests(unittest.TestCase):
    def test_scratch_contains_only_allowed_inputs_and_the_requested_diff(self):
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
            self.assertEqual({"billing.py", "spec.md", "validate.py"}, visible)
            for relative in visible:
                content = (scratch.path / relative).read_text(encoding="utf-8")
                self.assertNotIn("money-rounding-1", content)
                self.assertNotIn("Round every positive fractional cent up with math.ceil", content)
                self.assertNotIn("state-transition", content)

            base = subprocess.run(
                ("git", "show", f"{scratch.base_commit}:billing.py"), cwd=scratch.path,
                check=True, capture_output=True, text=True,
            ).stdout
            self.assertIn("math.ceil", base)
            self.assertIn("round(total_cents)", (scratch.path / "billing.py").read_text(encoding="utf-8"))
            diff = subprocess.run(
                ("git", "diff", scratch.base_commit), cwd=scratch.path,
                check=True, capture_output=True, text=True,
            ).stdout
            self.assertIn("-    return math.ceil(total_cents)", diff)
            self.assertIn("+    return round(total_cents)", diff)

    def test_case_directory_cannot_be_used_as_its_own_scratch_repo(self):
        case_dir = EVALUATION / "cases" / "money-rounding"
        with self.assertRaisesRegex(ValueError, "outside"):
            runner.materialize_case(case_dir, case_dir / "scratch")


if __name__ == "__main__":
    unittest.main(verbosity=2)
