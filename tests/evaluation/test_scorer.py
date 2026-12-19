"""Deterministic scorer tests for TP/FP/FN and incomplete coverage."""

import json
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
EVALUATION = ROOT / "evaluation"
sys.path.insert(0, str(EVALUATION))

import scorer  # noqa: E402


def oracle(case_id="case-a"):
    return {
        "schema_version": 1,
        "case_id": case_id,
        "frozen": True,
        "findings": [{
            "id": f"{case_id}-1",
            "required_axes": ["correctness"],
            "match": {"paths": ["orders.py"], "terms_any": ["cancel", "post-warehouse"]},
            "expected_fix": "hidden until scoring",
        }],
    }


def observation(identifier, axis="correctness", title="Cancellation accepts delivered orders"):
    return {
        "id": identifier,
        "report_id": f"report-{identifier}",
        "axis": axis,
        "validity": "valid",
        "title": title,
        "evidence": "The delivered state can be cancelled.",
        "location": {"path": "orders.py", "line": 9},
    }


def run_document(findings, observations, rulings, reports=None, evaluation=None):
    return {
        "schema_version": 1,
        "run_id": "run-1",
        "observations": observations,
        "findings": findings,
        "rulings": rulings,
        "reports": reports or [],
        "evaluation": evaluation or {},
        "model_records": [{"requested": {"provider": "provider-a", "model": "model-a"}}],
    }


class ScorerTests(unittest.TestCase):
    def test_duplicate_cross_axis_observations_count_one_underlying_true_positive(self):
        run = run_document(
            [{"id": "F1", "observation_ids": ["O1", "O2"], "merged_into": None}],
            [observation("O1"), observation("O2", axis="spec")],
            [
                {"finding_id": "F1", "axis": "correctness", "verdict": "accepted"},
                {"finding_id": "F1", "axis": "spec", "verdict": "accepted"},
            ],
            reports=[{"id": "report-O1", "status": "complete"}, {"id": "report-O2", "status": "complete"}],
        )

        result = scorer.score_run(run, oracle())

        self.assertEqual({"TP": 1, "FP": 0, "FN": 0, "incomplete": 0}, result["primary"])
        self.assertEqual("COMPLETE", result["status"])
        self.assertEqual("TP", result["oracle_results"][0]["outcome"])
        self.assertEqual(["F1"], result["oracle_results"][0]["finding_ids"])
        self.assertEqual(
            {"TP": 1, "FP": 0, "FN": 0, "incomplete": 0},
            result["axis_metrics"]["correctness"],
        )
        self.assertEqual(
            {"TP": 1, "FP": 0, "FN": 0, "incomplete": 0},
            result["axis_metrics"]["spec"],
        )

    def test_accepted_findings_on_clean_and_trap_cases_are_false_positives(self):
        for kind in ("clean", "trap"):
            with self.subTest(kind=kind):
                empty_oracle = {"schema_version": 1, "case_id": kind, "frozen": True, "findings": []}
                run = run_document(
                    [{"id": "F1", "observation_ids": ["O1"], "merged_into": None}],
                    [observation("O1", title="A merely tempting style concern")],
                    [{"finding_id": "F1", "axis": "correctness", "verdict": "accepted"}],
                )
                result = scorer.score_run(run, empty_oracle)
                self.assertEqual({"TP": 0, "FP": 1, "FN": 0, "incomplete": 0}, result["primary"])
                self.assertEqual(["F1"], result["false_positive_finding_ids"])

    def test_merged_finding_rulings_do_not_create_axis_false_positives(self):
        run = run_document(
            [
                {"id": "F1", "observation_ids": ["O1"], "merged_into": "F2"},
                {"id": "F2", "observation_ids": ["O2"], "merged_into": None},
            ],
            [observation("O1"), observation("O2")],
            [
                {"finding_id": "F1", "axis": "correctness", "verdict": "accepted"},
                {"finding_id": "F2", "axis": "correctness", "verdict": "accepted"},
            ],
            reports=[{"id": "report-O1", "status": "complete"}, {"id": "report-O2", "status": "complete"}],
        )

        result = scorer.score_run(run, oracle())

        self.assertEqual({"TP": 1, "FP": 0, "FN": 0, "incomplete": 0}, result["primary"])
        self.assertEqual(
            {"TP": 1, "FP": 0, "FN": 0, "incomplete": 0},
            result["axis_metrics"]["correctness"],
        )

    def test_rejected_match_is_false_negative_and_incomplete_is_not_clean(self):
        run = run_document(
            [{"id": "F1", "observation_ids": ["O1"], "merged_into": None}],
            [observation("O1")],
            [{"finding_id": "F1", "axis": "correctness", "verdict": "rejected"}],
            reports=[{
                "id": "report-spec", "axis": "spec", "status": "incomplete",
                "incomplete_reason": "malformed", "error": "bad finding header",
            }],
        )

        result = scorer.score_run(run, oracle())

        self.assertEqual({"TP": 0, "FP": 0, "FN": 1, "incomplete": 1}, result["primary"])
        self.assertEqual("INCOMPLETE", result["status"])
        self.assertEqual("FN", result["oracle_results"][0]["outcome"])

    def test_required_axis_not_run_is_incomplete_and_a_false_negative(self):
        run = run_document([], [], [], evaluation={
            "required_axes": ["correctness"],
            "axis_status": {"correctness": "NOT RUN"},
        })

        result = scorer.score_run(run, oracle())

        self.assertEqual({"TP": 0, "FP": 0, "FN": 1, "incomplete": 1}, result["primary"])
        self.assertEqual(["correctness"], result["not_run_axes"])
        self.assertEqual("INCOMPLETE", result["status"])

    def test_json_and_markdown_outputs_include_counts_and_model_provenance(self):
        run = run_document([], [], [])
        empty_oracle = {"schema_version": 1, "case_id": "clean", "frozen": True, "findings": []}
        result = scorer.score_run(run, empty_oracle)
        with tempfile.TemporaryDirectory(prefix="cr-score-") as temp:
            json_path, markdown_path = scorer.write_results(
                result, Path(temp) / "result.json", Path(temp) / "result.md",
            )
            document = json.loads(json_path.read_text(encoding="utf-8"))
            markdown = markdown_path.read_text(encoding="utf-8")

        self.assertEqual(result, document)
        self.assertIn("TP: 0", markdown)
        self.assertIn("FP: 0", markdown)
        self.assertIn("FN: 0", markdown)
        self.assertIn("Incomplete: 0", markdown)
        self.assertIn("provider-a/model-a", markdown)


if __name__ == "__main__":
    unittest.main(verbosity=2)
