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


def oracle(case_id="case-a", required_axes=("correctness",)):
    return {
        "schema_version": 1,
        "case_id": case_id,
        "frozen": True,
        "findings": [{
            "id": f"{case_id}-1",
            "required_axes": list(required_axes),
            "match": {"paths": ["orders.py"], "terms_any": ["cancel", "post-warehouse"]},
            "expected_fix": "hidden until scoring",
        }],
    }


def clean_oracle(case_id="clean"):
    return {
        "schema_version": 1, "case_id": case_id, "frozen": True, "findings": [],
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


def report(identifier, axis="correctness", status="complete"):
    return {"id": identifier, "axis": axis, "status": status}


def evaluation(required_axes=("correctness",), status=None):
    axes = list(required_axes)
    return {
        "required_axes": axes,
        "axis_status": status or {axis: "COMPLETE" for axis in axes},
    }


def run_document(
    findings, observations, rulings, reports=None, evaluation_metadata=None,
    model_identity=None,
):
    return {
        "schema_version": 1,
        "run_id": "run-1",
        "observations": observations,
        "findings": findings,
        "rulings": rulings,
        "reports": reports or [],
        "evaluation": evaluation_metadata if evaluation_metadata is not None else {},
        "model_records": [{"requested": {"provider": "provider-a", "model": "model-a"}}],
        "model_identity": model_identity,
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
            reports=[
                report("report-O1", "correctness"),
                report("report-O2", "spec"),
            ],
            evaluation_metadata=evaluation(("correctness", "spec")),
        )

        result = scorer.score_run(run, oracle(required_axes=("correctness", "spec")))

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
                empty_oracle = clean_oracle(kind)
                run = run_document(
                    [{"id": "F1", "observation_ids": ["O1"], "merged_into": None}],
                    [observation("O1", title="A merely tempting style concern")],
                    [{"finding_id": "F1", "axis": "correctness", "verdict": "accepted"}],
                    reports=[report("report-O1", "correctness")],
                    evaluation_metadata=evaluation(),
                )
                result = scorer.score_run(run, empty_oracle)
                self.assertEqual({"TP": 0, "FP": 1, "FN": 0, "incomplete": 0}, result["primary"])
                self.assertEqual("COMPLETE", result["status"])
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
            reports=[
                report("report-O1", "correctness"),
                report("report-O2", "correctness"),
            ],
            evaluation_metadata=evaluation(),
        )

        result = scorer.score_run(run, oracle())

        self.assertEqual({"TP": 1, "FP": 0, "FN": 0, "incomplete": 0}, result["primary"])
        self.assertEqual("COMPLETE", result["status"])
        self.assertEqual(
            {"TP": 1, "FP": 0, "FN": 0, "incomplete": 0},
            result["axis_metrics"]["correctness"],
        )

    def test_rejected_match_is_false_negative_and_incomplete_is_not_clean(self):
        run = run_document(
            [{"id": "F1", "observation_ids": ["O1"], "merged_into": None}],
            [observation("O1")],
            [{"finding_id": "F1", "axis": "correctness", "verdict": "rejected"}],
            reports=[
                report("report-O1", "correctness"),
                {
                    "id": "report-spec", "axis": "spec", "status": "incomplete",
                    "incomplete_reason": "malformed", "error": "bad finding header",
                },
            ],
            evaluation_metadata=evaluation(("correctness",)),
        )

        result = scorer.score_run(run, oracle())

        self.assertEqual({"TP": 0, "FP": 0, "FN": 1, "incomplete": 1}, result["primary"])
        self.assertEqual("INCOMPLETE", result["status"])
        self.assertEqual("FN", result["oracle_results"][0]["outcome"])

    def test_required_axis_not_run_is_incomplete_and_a_false_negative(self):
        run = run_document(
            [], [], [],
            evaluation_metadata=evaluation(("correctness",), {"correctness": "NOT RUN"}),
        )

        result = scorer.score_run(run, oracle())

        self.assertEqual({"TP": 0, "FP": 0, "FN": 1, "incomplete": 1}, result["primary"])
        self.assertEqual(["correctness"], result["not_run_axes"])
        self.assertEqual("INCOMPLETE", result["status"])

    def test_empty_run_is_incomplete_not_a_complete_clean_result(self):
        for metadata in (None, {}):
            with self.subTest(metadata=metadata):
                run = run_document([], [], [], evaluation_metadata=metadata or {})
                result = scorer.score_run(run, clean_oracle())
                self.assertEqual("INCOMPLETE", result["status"])
                self.assertGreater(result["primary"]["incomplete"], 0)
                self.assertIn("INCOMPLETE", scorer.markdown(result))

    def test_clean_oracle_without_reports_is_incomplete_even_with_metadata(self):
        run = run_document(
            [], [], [], reports=[], evaluation_metadata=evaluation(("correctness",)),
        )
        result = scorer.score_run(run, clean_oracle())
        self.assertEqual("INCOMPLETE", result["status"])
        self.assertGreater(result["primary"]["incomplete"], 0)

    def test_missing_or_invalid_required_axes_metadata_is_incomplete(self):
        for metadata in (
            {},
            {"required_axes": []},
            {"required_axes": "correctness"},
            {"required_axes": ["correctness", "not-an-axis"]},
        ):
            with self.subTest(metadata=metadata):
                run = run_document(
                    [], [], [],
                    reports=[report("report-O1", "correctness")],
                    evaluation_metadata=metadata,
                )
                result = scorer.score_run(run, clean_oracle())
                self.assertEqual("INCOMPLETE", result["status"])
                self.assertGreater(result["primary"]["incomplete"], 0)

    def test_complete_clean_reports_for_every_required_axis_are_complete(self):
        run = run_document(
            [], [], [],
            reports=[
                report("report-correctness", "correctness"),
                report("report-spec", "spec"),
                report("report-standards", "standards"),
            ],
            evaluation_metadata=evaluation(("correctness", "spec", "standards")),
        )
        result = scorer.score_run(run, clean_oracle())
        self.assertEqual("COMPLETE", result["status"])
        self.assertEqual({"TP": 0, "FP": 0, "FN": 0, "incomplete": 0}, result["primary"])
        self.assertEqual([], result["not_run_axes"])

    def test_uncovered_or_incomplete_required_report_is_incomplete(self):
        for reports in (
            [report("report-correctness", "correctness")],
            [
                report("report-correctness", "correctness"),
                report("report-spec", "spec", status="incomplete"),
            ],
        ):
            with self.subTest(reports=reports):
                run = run_document(
                    [], [], [], reports=reports,
                    evaluation_metadata=evaluation(("correctness", "spec")),
                )
                result = scorer.score_run(run, clean_oracle())
                self.assertEqual("INCOMPLETE", result["status"])
                self.assertGreater(result["primary"]["incomplete"], 0)

    def test_defective_match_on_a_required_not_run_axis_is_incomplete_and_fn(self):
        run = run_document(
            [{"id": "F1", "observation_ids": ["O1"], "merged_into": None}],
            [observation("O1")],
            [{"finding_id": "F1", "axis": "correctness", "verdict": "accepted"}],
            reports=[report("report-O1", "correctness")],
            evaluation_metadata=evaluation(
                ("correctness", "spec"),
                {"correctness": "COMPLETE", "spec": "NOT RUN"},
            ),
        )
        result = scorer.score_run(run, oracle(required_axes=("correctness", "spec")))
        self.assertEqual("INCOMPLETE", result["status"])
        self.assertEqual(["spec"], result["not_run_axes"])
        self.assertEqual("FN", result["oracle_results"][0]["outcome"])
        self.assertEqual({"TP": 0, "FP": 0, "FN": 1, "incomplete": 1}, result["primary"])

    def test_json_and_markdown_outputs_include_counts_and_real_model_provenance(self):
        identity = {
            "declaration": "CROSS-MODEL VERIFIED",
            "reviewer_families_line": "REVIEWER FAMILIES: 2",
        }
        run = run_document(
            [], [], [],
            reports=[report("report-clean", "correctness")],
            evaluation_metadata=evaluation(("correctness",)),
            model_identity=identity,
        )
        run["model_records"] = [{
            "name": "reviewer-a",
            "requested": {"provider": "provider-a", "model": "model-a"},
            "actual": {"provider": "provider-a", "model": "model-a"},
        }]
        run["model_identities"] = [{"should": "not be read"}]
        result = scorer.score_run(run, clean_oracle())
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
        self.assertIn("CROSS-MODEL VERIFIED", markdown)
        self.assertEqual(identity, document["model_provenance"]["model_identity"])
        self.assertEqual(run["model_records"], document["model_provenance"]["model_records"])
        self.assertNotIn("model_identities", document["model_provenance"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
