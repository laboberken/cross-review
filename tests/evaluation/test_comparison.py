"""Comparison invariants and per-repetition result retention."""

from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
EVALUATION = ROOT / "evaluation"
sys.path.insert(0, str(EVALUATION))

import comparison  # noqa: E402
import report  # noqa: E402


class ComparisonTests(unittest.TestCase):
    def test_primary_panels_are_equal_size_and_single_reviewer_is_separate(self):
        config = comparison.load_comparison(EVALUATION / "comparison.json")

        self.assertGreaterEqual(config["repetitions"], 3)
        primary = [panel for panel in config["panels"] if panel["role"] == "primary"]
        baseline = [panel for panel in config["panels"] if panel["role"] == "cost-baseline"]
        self.assertEqual(2, len(primary))
        self.assertEqual({3}, {len(panel["reviewers"]) for panel in primary})
        self.assertEqual(1, len(baseline))
        self.assertEqual(1, len(baseline[0]["reviewers"]))
        same, cross = primary
        self.assertEqual(1, len({reviewer["family"] for reviewer in same["reviewers"]}))
        self.assertGreater(len({reviewer["family"] for reviewer in cross["reviewers"]}), 1)
        self.assertEqual(config["fixed"]["axes_lenses"], [panel["axes_lenses"] for panel in primary][0])
        for panel in primary:
            self.assertEqual(config["fixed"]["axes_lenses"], panel["axes_lenses"])
            self.assertEqual(
                ["correctness", "spec", "standards"], panel["required_axes"],
            )
        self.assertEqual(["correctness"], baseline[0]["required_axes"])
        self.assertIn("<BASE> <SNAP>", config["fixed"]["scope"])
        for panel in config["panels"]:
            self.assertEqual(config["fixed"]["controller"], panel["controller"])
            self.assertEqual(config["fixed"]["intent"], panel["intent"])
            self.assertEqual(config["fixed"]["scope"], panel["scope"])
            self.assertEqual(config["fixed"]["packet"], panel["packet"])

    def test_three_repetitions_retain_individual_metrics_and_variance(self):
        results = []
        for repetition, true_positives in enumerate((0, 1, 1), start=1):
            results.append({
                "schema_version": 1,
                "case_id": "case-a",
                "run_id": f"run-{repetition}",
                "status": "COMPLETE",
                "primary": {"TP": true_positives, "FP": 0, "FN": 1 - true_positives, "incomplete": 0},
                "evaluation": {"comparison_id": "comparison-v1", "panel_id": "cross-model", "repetition": repetition},
                "model_provenance": {
                    "model_records": [{
                        "name": "reviewer-a",
                        "requested": {"provider": "provider-a", "model": "model-a"},
                        "actual": {"provider": "provider-a", "model": "model-a"},
                    }],
                    "model_identity": {
                        "declaration": "CROSS-MODEL VERIFIED",
                        "reviewer_families_line": "REVIEWER FAMILIES: 2",
                    },
                },
            })

        with tempfile.TemporaryDirectory(prefix="cr-report-") as temp:
            summary = report.write_summary(
                results, Path(temp) / "summary.json", Path(temp) / "summary.md",
            )
            markdown = (Path(temp) / "summary.md").read_text(encoding="utf-8")

        self.assertEqual(3, len(summary["runs"]))
        self.assertEqual(1, len(summary["groups"]))
        group = summary["groups"][0]
        self.assertEqual([1, 2, 3], [run["repetition"] for run in group["repetitions"]])
        self.assertEqual([0, 1, 1], [run["primary"]["TP"] for run in group["repetitions"]])
        self.assertAlmostEqual(2 / 9, group["variance"]["TP"]["population_variance"])
        self.assertIn("run-1", markdown)
        self.assertIn("run-2", markdown)
        self.assertIn("run-3", markdown)
        self.assertIn("0.222222", markdown)
        self.assertIn("CROSS-MODEL VERIFIED", markdown)
        self.assertIn("provider-a/model-a", markdown)


if __name__ == "__main__":
    unittest.main(verbosity=2)
