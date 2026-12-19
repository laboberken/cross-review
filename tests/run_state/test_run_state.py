"""Deterministic tests for the run-local cross-review domain state."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "skills" / "cross-review" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import run_state  # noqa: E402


class RunStateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="cr-run-state-")
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name) / "repo"
        self.repo.mkdir()
        subprocess.run(
            ("git", "init", "-q", "."), cwd=self.repo, check=True,
            capture_output=True, text=True,
        )

    def test_initialize_creates_unique_scoped_runs_with_original_snapshots(self):
        first = run_state.RunState.initialize(
            self.repo, "base-tree", "snapshot-tree", run_id="first-run",
        )
        second = run_state.RunState.initialize(
            self.repo, "base-tree", "snapshot-tree", run_id="second-run",
        )

        self.assertNotEqual(first.run_dir, second.run_dir)
        self.assertEqual(
            first.run_dir,
            (self.repo / ".git" / "cross-review" / "runs" / "first-run").resolve(),
        )
        self.assertTrue((first.run_dir / "run.json").is_file())
        self.assertTrue((second.run_dir / "run.json").is_file())
        automatic_first = run_state.RunState.initialize(
            self.repo, "base-tree", "snapshot-tree",
        )
        automatic_second = run_state.RunState.initialize(
            self.repo, "base-tree", "snapshot-tree",
        )
        self.assertNotEqual(automatic_first.run_dir, automatic_second.run_dir)
        self.assertEqual(automatic_first.data["run_id"], automatic_first.run_dir.name)
        self.assertEqual(automatic_second.data["run_id"], automatic_second.run_dir.name)

        loaded = run_state.RunState.load(first.run_dir)
        data = loaded.data
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(data["run_id"], "first-run")
        self.assertEqual(data["original_base"], "base-tree")
        self.assertEqual(data["original_snapshot"], "snapshot-tree")
        self.assertEqual(data["observations"], [])
        self.assertEqual(data["findings"], [])
        self.assertEqual(data["rulings"], [])
        self.assertEqual(data["resolutions"], [])
        self.assertEqual(data["gate_result"], {"status": "NOT RUN"})

    def test_same_line_defects_stay_separate_and_moved_defect_keeps_identity(self):
        state = run_state.RunState.initialize(
            self.repo, "base-tree", "snapshot-tree", run_id="identity-run",
        )
        first_report = (
            b"AXIS: correctness | LENS: skeptic\r\n"
            b"COVERED: orders\r\n"
            b"NOT COVERED: none\r\n"
            b"[P1] Rejects cancellation too late - orders.py:9\r\n"
            b"Shipped orders can be cancelled.\r\n"
            b"[P2] Ignores discount - orders.py:9\r\n"
            b"The discount argument is never applied.\r\n"
        )
        imported = state.import_report("reviewer-a", 1, first_report)
        self.assertEqual(len(imported["observation_ids"]), 2)
        first_id, second_id = imported["observation_ids"]
        observations = {item["id"]: item for item in state.data["observations"]}
        self.assertEqual(observations[first_id]["location"], {"path": "orders.py", "line": 9})
        self.assertEqual(observations[second_id]["location"], {"path": "orders.py", "line": 9})
        self.assertEqual(observations[first_id]["severity"], "P1")
        self.assertEqual(observations[first_id]["axis"], "correctness")
        self.assertEqual(observations[first_id]["lens"], "skeptic")
        self.assertEqual(observations[first_id]["reviewer"], "reviewer-a")
        self.assertEqual(observations[first_id]["round"], 1)
        self.assertEqual(observations[first_id]["validity"], "valid")

        first_finding = state.create_finding([first_id])
        second_finding = state.create_finding([second_id])
        self.assertNotEqual(first_finding["id"], second_finding["id"])
        original_observations = state.data["observations"]
        raw_path = state.run_dir / imported["raw_path"]
        self.assertEqual(raw_path.read_bytes(), first_report)

        moved_report = (
            b"AXIS: correctness | LENS: skeptic\n"
            b"COVERED: changed orders\n"
            b"NOT COVERED: none\n"
            b"[P1] Rejects cancellation too late - orders.py:27\n"
            b"The guard still permits cancellation after shipment.\n"
        )
        moved = state.import_report("reviewer-a", 2, moved_report)
        moved_id = moved["observation_ids"][0]
        state.associate(first_finding["id"], [moved_id])

        findings = {item["id"]: item for item in state.data["findings"]}
        self.assertEqual(
            findings[first_finding["id"]]["observation_ids"], [first_id, moved_id],
        )
        self.assertEqual(findings[second_finding["id"]]["observation_ids"], [second_id])
        self.assertEqual(state.data["observations"][:2], original_observations)
        moved_observation = state.data["observations"][-1]
        self.assertEqual(moved_observation["location"], {"path": "orders.py", "line": 27})

    def test_cross_axis_observations_share_one_finding_without_sharing_rulings(self):
        state = run_state.RunState.initialize(
            self.repo, "base-tree", "snapshot-tree", run_id="axis-run", fix=True,
        )
        observation_ids = []
        for reviewer, axis, lens in (
            ("reviewer-c", "correctness", "skeptic"),
            ("reviewer-s", "spec", "skeptic"),
            ("reviewer-t", "standards", "architect"),
        ):
            raw = (
                f"AXIS: {axis} | LENS: {lens}\n"
                "COVERED: refund behavior\n"
                "NOT COVERED: none\n"
                "[P1] Refund rounds down - orders.py:14\n"
                f"The {axis} reviewer demonstrates the same underlying defect.\n"
            ).encode("utf-8")
            observation_ids.extend(state.import_report(reviewer, 1, raw)["observation_ids"])

        finding = state.create_finding(observation_ids)
        state.record_ruling(finding["id"], "correctness", "accepted", "reproduced")
        state.record_ruling(finding["id"], "spec", "accepted", "spec line 8 requires ceil")
        state.record_ruling(finding["id"], "standards", "rejected", "not a standards defect")
        authorization = state.record_authorization(
            [finding["id"]], ["orders.py"], "correct the rounding defect",
        )
        state.record_resolution(
            finding["id"], "FIXED", "snapshot contains ceil and regression test", "fixed-tree",
            authorization_id=authorization["id"], changed_paths=["orders.py"],
        )

        exported = json.loads(state.export_json())
        self.assertEqual(len(exported["findings"]), 1)
        self.assertEqual(len(exported["observations"]), 3)
        self.assertEqual(len(exported["rulings"]), 3)
        rulings = {(item["finding_id"], item["axis"]): item for item in exported["rulings"]}
        self.assertEqual(rulings[(finding["id"], "correctness")]["verdict"], "accepted")
        self.assertEqual(rulings[(finding["id"], "spec")]["verdict"], "accepted")
        self.assertEqual(rulings[(finding["id"], "standards")]["verdict"], "rejected")
        self.assertEqual(exported["resolutions"][0]["status"], "FIXED")
        self.assertEqual(exported["resolutions"][0]["snapshot"], "fixed-tree")
        self.assertEqual(state.export_json(), state.export_json())

        markdown = state.export_markdown()
        self.assertIn("## Correctness", markdown)
        self.assertIn("## Spec", markdown)
        self.assertIn("## Standards", markdown)
        self.assertIn("Accepted findings: 1", markdown)
        self.assertIn("Ruling: ACCEPTED", markdown)
        self.assertIn("Ruling: REJECTED", markdown)
        self.assertIn("Resolution: FIXED", markdown)
        self.assertEqual(markdown, state.export_markdown())

    def test_missing_malformed_and_timed_out_reports_are_incomplete_not_clean(self):
        state = run_state.RunState.initialize(
            self.repo, "base-tree", "snapshot-tree", run_id="incomplete-run",
        )
        missing = state.record_incomplete(
            "reviewer-missing", 1, "correctness", "skeptic", "missing", "no output",
        )
        malformed_bytes = (
            b"AXIS: spec | LENS: skeptic\n"
            b"COVERED: refund spec\n"
            b"NOT COVERED: none\n"
            b"[P1] this entry has no location or evidence\n"
        )
        malformed = state.import_report("reviewer-malformed", 1, malformed_bytes)
        timeout = state.record_incomplete(
            "reviewer-timeout", 1, "standards", "architect", "timeout", "30s elapsed",
        )
        clean = state.import_report(
            "reviewer-clean", 1,
            b"AXIS: standards | LENS: minimalist\n"
            b"COVERED: all changes\n"
            b"NOT COVERED: none\n"
            b"No findings.\n",
        )

        self.assertEqual(missing["status"], "incomplete")
        self.assertEqual(malformed["status"], "incomplete")
        self.assertEqual(timeout["status"], "incomplete")
        self.assertEqual(clean["status"], "complete")
        self.assertEqual(clean["observation_ids"], [])
        incomplete_observations = [
            item for item in state.data["observations"] if item["validity"] == "incomplete"
        ]
        self.assertEqual(len(incomplete_observations), 3)
        self.assertEqual(
            {item["incomplete_reason"] for item in incomplete_observations},
            {"missing", "malformed", "timeout"},
        )
        malformed_raw = state.run_dir / malformed["raw_path"]
        self.assertEqual(malformed_raw.read_bytes(), malformed_bytes)

        markdown = state.export_markdown()
        self.assertEqual(markdown.count("Coverage: INCOMPLETE"), 3)
        self.assertIn("missing", markdown)
        self.assertIn("malformed", markdown)
        self.assertIn("timeout", markdown)
        self.assertNotIn("No findings.", markdown)

    def test_headerless_markdown_is_valid_undeclared_and_malformed_is_visible(self):
        state = run_state.RunState.initialize(
            self.repo, "base-tree", "snapshot-tree", run_id="undeclared-run",
        )
        imported = state.import_report(
            "reviewer-a", 1,
            b"[P2] Headerless contract finding - orders.py:12\n"
            b"The omitted header is allowed by the reviewer contract.\n",
        )
        malformed = state.import_report("reviewer-b", 1, b"not a finding report\n")

        observation = state.data["observations"][0]
        self.assertEqual(observation["axis"], "undeclared")
        self.assertEqual(observation["lens"], "undeclared")
        self.assertEqual(malformed["status"], "incomplete")
        self.assertEqual(malformed["axis"], "undeclared")
        markdown = state.export_markdown()
        self.assertIn("## Undeclared", markdown)
        self.assertIn(observation["id"], markdown)
        self.assertIn("Coverage: INCOMPLETE", markdown)

    def test_repeated_commands_are_idempotent_and_leave_stable_json(self):
        state = run_state.RunState.initialize(
            self.repo, "base-tree", "snapshot-tree", run_id="retry-run",
        )
        raw = (
            b"AXIS: correctness | LENS: skeptic\n"
            b"COVERED: total\n"
            b"NOT COVERED: none\n"
            b"[P1] Discount ignored - orders.py:8\n"
            b"Passing a discount does not change the total.\n"
        )
        first = state.import_report("reviewer-a", 1, raw)
        before_retry = (state.run_dir / "run.json").read_bytes()
        retry = state.import_report("reviewer-a", 1, raw)
        self.assertEqual(retry, first)
        self.assertEqual((state.run_dir / "run.json").read_bytes(), before_retry)
        self.assertEqual(len(state.data["observations"]), 1)
        self.assertEqual(len(state.data["reports"]), 1)

        malformed_bytes = b"AXIS: spec | LENS: skeptic\nnot a contracted report\n"
        malformed = state.import_report("reviewer-b", 1, malformed_bytes)
        self.assertEqual(state.import_report("reviewer-b", 1, malformed_bytes), malformed)
        missing = state.record_incomplete(
            "reviewer-c", 1, "standards", "architect", "missing", "no output",
        )
        self.assertEqual(
            state.record_incomplete(
                "reviewer-c", 1, "standards", "architect", "missing", "no output",
            ),
            missing,
        )
        self.assertEqual(len(state.data["observations"]), 3)
        self.assertEqual(len(state.data["reports"]), 3)

        finding = state.create_finding(first["observation_ids"])
        self.assertEqual(state.create_finding(first["observation_ids"]), finding)
        self.assertEqual(len(state.data["findings"]), 1)
        ruling = state.record_ruling(finding["id"], "correctness", "accepted", "reproduced")
        before_ruling_retry = (state.run_dir / "run.json").read_bytes()
        self.assertEqual(
            state.record_ruling(finding["id"], "correctness", "accepted", "reproduced"),
            ruling,
        )
        self.assertEqual((state.run_dir / "run.json").read_bytes(), before_ruling_retry)
        resolution = state.record_resolution(
            finding["id"], "OPEN", "awaiting an authorized fix", "snapshot-tree",
        )
        self.assertEqual(
            state.record_resolution(
                finding["id"], "OPEN", "awaiting an authorized fix", "snapshot-tree",
            ),
            resolution,
        )
        self.assertEqual(len(state.data["rulings"]), 1)
        self.assertEqual(len(state.data["resolutions"]), 1)

    def test_failed_atomic_replace_preserves_disk_and_in_memory_state(self):
        state = run_state.RunState.initialize(
            self.repo, "base-tree", "snapshot-tree", run_id="atomic-run",
        )
        report = state.import_report(
            "reviewer-a", 1,
            b"AXIS: correctness | LENS: skeptic\n"
            b"COVERED: total\n"
            b"NOT COVERED: none\n"
            b"[P1] Discount ignored - orders.py:8\n"
            b"The discount is not applied.\n",
        )
        finding = state.create_finding(report["observation_ids"])
        before = (state.run_dir / "run.json").read_bytes()
        before_data = state.data

        with mock.patch("run_state.os.replace", side_effect=OSError("simulated failure")):
            with self.assertRaisesRegex(OSError, "simulated failure"):
                state.record_ruling(finding["id"], "correctness", "accepted", "reproduced")

        self.assertEqual((state.run_dir / "run.json").read_bytes(), before)
        self.assertEqual(state.data, before_data)
        self.assertEqual(run_state.RunState.load(state.run_dir).data, before_data)
        self.assertEqual(list(state.run_dir.glob("*.tmp")), [])

    def test_merge_and_split_reassociate_without_deleting_observations_or_reusing_ids(self):
        state = run_state.RunState.initialize(
            self.repo, "base-tree", "snapshot-tree", run_id="lineage-run",
        )
        report = state.import_report(
            "reviewer-a", 1,
            b"AXIS: correctness | LENS: skeptic\n"
            b"COVERED: three cases\n"
            b"NOT COVERED: none\n"
            b"[P1] First defect - orders.py:3\n"
            b"First worked example.\n"
            b"[P1] Second defect - orders.py:4\n"
            b"Second worked example.\n"
            b"[P2] Third defect - orders.py:5\n"
            b"Third worked example.\n",
        )
        first_id, second_id, third_id = report["observation_ids"]
        source = state.create_finding([first_id, second_id])
        target = state.create_finding([third_id])
        state.record_ruling(source["id"], "correctness", "accepted", "confirmed")
        state.record_ruling(target["id"], "correctness", "accepted", "confirmed")
        original_observations = state.data["observations"]

        merged = state.merge_findings(target["id"], [source["id"]], "same root cause")
        self.assertEqual(merged["observation_ids"], [third_id, first_id, second_id])
        self.assertEqual(state.merge_findings(
            target["id"], [source["id"]], "same root cause",
        ), merged)
        findings = {item["id"]: item for item in state.data["findings"]}
        self.assertEqual(findings[source["id"]]["merged_into"], target["id"])
        self.assertEqual(findings[source["id"]]["observation_ids"], [])

        split = state.split_finding(target["id"], [second_id], "different root cause")
        self.assertNotIn(split["id"], {source["id"], target["id"]})
        self.assertEqual(split["observation_ids"], [second_id])
        self.assertEqual(split["source_finding_ids"], [target["id"]])
        self.assertEqual(split["split_reason"], "different root cause")
        self.assertEqual(
            state.split_finding(target["id"], [second_id], "different root cause"), split,
        )
        self.assertEqual(len(state.data["findings"]), 3)
        self.assertEqual(state.data["observations"], original_observations)
        self.assertEqual(state.data["next_finding_id"], 4)
        self.assertIn("Accepted findings: 1", state.export_markdown())

    def test_authorization_is_scoped_to_current_accepted_findings(self):
        state = run_state.RunState.initialize(
            self.repo, "base-tree", "snapshot-tree", run_id="authorization-run", fix=True,
        )
        report = state.import_report(
            "reviewer-a", 1,
            b"AXIS: correctness | LENS: skeptic\n"
            b"COVERED: two cases\n"
            b"NOT COVERED: none\n"
            b"[P1] Accepted defect - orders.py:3\n"
            b"A demonstrated defect.\n"
            b"[P2] Rejected defect - orders.py:8\n"
            b"A report the controller rejects.\n",
        )
        accepted_observation, rejected_observation = report["observation_ids"]
        accepted = state.create_finding([accepted_observation])
        rejected = state.create_finding([rejected_observation])
        state.record_ruling(accepted["id"], "correctness", "accepted", "reproduced")
        state.record_ruling(rejected["id"], "correctness", "rejected", "not a defect")

        with self.assertRaisesRegex(ValueError, "accepted finding"):
            state.record_authorization([rejected["id"]], ["orders.py"], "fix rejected defect")
        with self.assertRaisesRegex(ValueError, "accepted finding"):
            state.record_resolution(
                rejected["id"], "FIXED", "claimed fixed", "untrusted-tree",
            )

        authorization = state.record_authorization(
            [accepted["id"]], ["orders.py", "tests/test_orders.py"], "correct the defect",
        )
        self.assertEqual(authorization["finding_ids"], [accepted["id"]])
        self.assertEqual(authorization["paths"], ["orders.py", "tests/test_orders.py"])
        self.assertEqual(authorization["intent"], "correct the defect")
        self.assertEqual(
            state.record_authorization(
                [accepted["id"]], ["orders.py", "tests/test_orders.py"], "correct the defect",
            ),
            authorization,
        )
        expanded = state.record_authorization(
            [accepted["id"]], ["orders.py", "tests/test_orders.py", "billing.py"],
            "correct the defect",
        )
        self.assertNotEqual(expanded["id"], authorization["id"])
        self.assertEqual(len(state.data["authorizations"]), 2)

    def test_model_identity_result_is_recorded_idempotently_and_exported(self):
        state = run_state.RunState.initialize(
            self.repo, "base-tree", "snapshot-tree", run_id="model-run",
        )
        declaration = {
            "schema_version": 1,
            "registry_version": "test-v1",
            "declaration": "CROSS-MODEL VERIFIED",
            "reviewer_families": ["moonshot"],
            "reviewer_family_count": 1,
            "reviewer_families_line": "REVIEWER FAMILIES: 1",
            "participants": [
                {
                    "name": "controller", "role": "controller", "transport": "L2",
                    "requested": {"provider": "custom", "model": "deepseek-v4.1-flash", "variant": None},
                    "actual": {"provider": "custom", "model": "deepseek-v4.1-flash", "variant": None},
                    "family": "deepseek", "conflicts": [],
                },
                {
                    "name": "reviewer-a", "role": "reviewer", "transport": "L2",
                    "pair": "Skeptic@Correctness",
                    "requested": {"provider": "opencode-go", "model": "kimi-k3.1-pro", "variant": None},
                    "actual": {"provider": "opencode-go", "model": "kimi-k3.1-pro", "variant": None},
                    "family": "moonshot", "conflicts": [],
                },
            ],
        }
        recorded = state.record_model_identity(declaration)
        self.assertEqual(recorded, declaration)
        before_retry = (state.run_dir / "run.json").read_bytes()
        self.assertEqual(state.record_model_identity(declaration), declaration)
        self.assertEqual((state.run_dir / "run.json").read_bytes(), before_retry)

        data = state.data
        self.assertEqual(data["model_records"], declaration["participants"])
        self.assertEqual(data["model_identity"], declaration)
        markdown = state.export_markdown()
        self.assertIn("CROSS-MODEL VERIFIED", markdown)
        self.assertIn("REVIEWER FAMILIES: 1", markdown)
        self.assertIn("controller", markdown)
        self.assertIn("reviewer-a", markdown)
        self.assertIn("requested custom/deepseek-v4.1-flash", markdown)
        self.assertIn("actual opencode-go/kimi-k3.1-pro", markdown)
        self.assertIn("Skeptic@Correctness", markdown)

        with self.assertRaisesRegex(ValueError, "declaration"):
            state.record_model_identity({
                "schema_version": 1,
                "declaration": "MAYBE",
                "reviewer_families": [],
                "reviewer_families_line": "REVIEWER FAMILIES: 0",
                "participants": [],
            })
        self.assertEqual(state.data["model_identity"], declaration)

    def test_cli_persists_retries_and_exports_json_and_markdown(self):
        script = SCRIPTS / "run_state.py"

        def cli(*arguments):
            return subprocess.run(
                (sys.executable, str(script), *map(str, arguments)),
                cwd=self.repo, check=True, capture_output=True, text=True,
            )

        initialized = cli(
            "init", "--repo", self.repo, "--base", "base-tree",
            "--snapshot", "snapshot-tree", "--run-id", "cli-run", "--fix",
        )
        run_dir = Path(initialized.stdout.strip())
        raw = (
            b"AXIS: correctness | LENS: skeptic\r\n"
            b"COVERED: orders\r\n"
            b"NOT COVERED: none\r\n"
            b"[P1] Discount ignored - orders.py:8\r\n"
            b"The discount is not applied.\r\n"
        )
        raw_file = Path(self.temp.name) / "review.md"
        raw_file.write_bytes(raw)
        imported = json.loads(cli(
            "import-report", "--run-dir", run_dir, "--reviewer", "reviewer-a",
            "--round", 1, "--report", raw_file,
        ).stdout)
        retried = json.loads(cli(
            "import-report", "--run-dir", run_dir, "--reviewer", "reviewer-a",
            "--round", 1, "--report", raw_file,
        ).stdout)
        self.assertEqual(retried, imported)
        finding = json.loads(cli(
            "create-finding", "--run-dir", run_dir,
            "--observation", *imported["observation_ids"],
        ).stdout)
        cli(
            "rule", "--run-dir", run_dir, "--finding", finding["id"],
            "--axis", "correctness", "--verdict", "accepted", "--reason", "reproduced",
        )
        authorization = json.loads(cli(
            "authorize", "--run-dir", run_dir, "--finding", finding["id"],
            "--path", "orders.py", "--intent", "correct the discount defect",
        ).stdout)
        cli(
            "resolve", "--run-dir", run_dir, "--finding", finding["id"],
            "--status", "FIXED", "--evidence", "regression test passes",
            "--snapshot", "fixed-tree", "--authorization", authorization["id"],
            "--changed-path", "orders.py",
        )
        cli(
            "incomplete", "--run-dir", run_dir, "--reviewer", "reviewer-b",
            "--round", 1, "--axis", "spec", "--lens", "skeptic",
            "--kind", "timeout", "--reason", "30s elapsed",
        )

        exported = json.loads(cli("export", "--run-dir", run_dir, "--format", "json").stdout)
        self.assertEqual(len(exported["observations"]), 2)
        self.assertEqual(len(exported["reports"]), 2)
        self.assertEqual((run_dir / imported["raw_path"]).read_bytes(), raw)
        report_path = run_dir / "report.md"
        cli(
            "export", "--run-dir", run_dir, "--format", "markdown",
            "--output", report_path,
        )
        markdown = report_path.read_text(encoding="utf-8")
        self.assertIn(finding["id"], markdown)
        self.assertIn("Resolution: FIXED", markdown)
        self.assertIn("Coverage: INCOMPLETE", markdown)
        self.assertTrue(markdown.endswith("FIX LOOP COMPLETE — 1 of 1 fixed\n"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
