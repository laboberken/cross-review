"""Acceptance scenario 7: the cumulative Integration Gate and its failure modes."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import uuid


ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "skills" / "cross-review" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import run_state  # noqa: E402


class GateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="cr-gate-")
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name) / "repo"
        self.repo.mkdir()
        subprocess.run(
            ("git", "init", "-q", "."), cwd=self.repo, check=True,
            capture_output=True, text=True,
        )
        subprocess.run(
            ("git", "config", "user.email", "gate@example.invalid"),
            cwd=self.repo, check=True, capture_output=True, text=True,
        )
        subprocess.run(
            ("git", "config", "user.name", "gate-fixture"),
            cwd=self.repo, check=True, capture_output=True, text=True,
        )

    def git(self, *args):
        return subprocess.run(
            ("git",) + args, cwd=self.repo, check=True,
            capture_output=True, text=True,
        ).stdout.strip()

    def write(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit_base(self, files):
        for name, text in files.items():
            self.write(name, text)
        self.git("add", "-A")
        self.git("commit", "-qm", "base", "--allow-empty")
        return self.git("rev-parse", "HEAD"), self.snapshot()

    def snapshot(self):
        index = Path(self.temp.name) / f"index-{uuid.uuid4().hex}"
        env = os.environ.copy()
        env["GIT_INDEX_FILE"] = str(index)
        try:
            subprocess.run(
                ("git", "read-tree", "HEAD"), cwd=self.repo, env=env,
                check=True, capture_output=True, text=True,
            )
            subprocess.run(
                ("git", "add", "-A"), cwd=self.repo, env=env,
                check=True, capture_output=True, text=True,
            )
            return subprocess.run(
                ("git", "write-tree"), cwd=self.repo, env=env,
                check=True, capture_output=True, text=True,
            ).stdout.strip()
        finally:
            try:
                index.unlink()
            except FileNotFoundError:
                pass

    def report(self, axis, lens, body):
        return (
            f"AXIS: {axis} | LENS: {lens}\n"
            "COVERED: reviewed scope\n"
            "NOT COVERED: none\n"
            + body
        ).encode("utf-8")

    def clean_gate_report(self, *args, **kwargs):
        return self.report("correctness", "skeptic", "No findings.\n")

    def run_check_script(self):
        return subprocess.run(
            (sys.executable, "-B", "check.py"), cwd=self.repo,
            capture_output=True, text=True,
        )

    def test_cumulative_gate_catches_interaction_regression_across_clean_deltas(self):
        base, base_snap = self.commit_base({
            "a.py": "def a():\n    return 0\n",
            "b.py": "def b():\n    return 1\n",
            "check.py": (
                "from a import a\n"
                "from b import b\n"
                "assert a() != b(), 'interaction regression'\n"
            ),
        })
        state = run_state.RunState.initialize(
            self.repo, base, base_snap, run_id="gate-interaction", fix=True,
        )
        test_command = f'"{sys.executable}" -B check.py'
        state.record_preflight_test_command(test_command)

        round_one = state.import_report(
            "reviewer-a", 1,
            self.report(
                "correctness", "skeptic",
                "[P1] First delta defect - a.py:1\n"
                "The first defect is demonstrable.\n"
                "[P1] Second delta defect - b.py:1\n"
                "The second defect is demonstrable.\n",
            ),
        )
        first, second = [
            state.create_finding([observation_id])
            for observation_id in round_one["observation_ids"]
        ]
        for finding in (first, second):
            state.record_ruling(finding["id"], "correctness", "accepted", "reproduced")
        authorization = state.record_authorization(
            [first["id"], second["id"]], ["a.py", "b.py"], "fix both defects",
        )

        self.write("a.py", "def a():\n    return 2\n")
        first_snap = self.snapshot()
        state.record_resolution(
            first["id"], "FIXED", "a now returns 2", first_snap,
            authorization_id=authorization["id"], changed_paths=["a.py"],
        )
        self.assertEqual(self.run_check_script().returncode, 0)
        state.import_report(
            "reviewer-a", 2,
            self.report("correctness", "skeptic", "No findings.\n"),
        )

        self.write("b.py", "def b():\n    return 2\n")
        final_snap = self.snapshot()
        state.record_resolution(
            second["id"], "FIXED", "b now returns 2", final_snap,
            authorization_id=authorization["id"], changed_paths=["b.py"],
        )
        self.assertNotEqual(self.run_check_script().returncode, 0)
        state.import_report(
            "reviewer-a", 3,
            self.report("correctness", "skeptic", "No findings.\n"),
        )

        rounds_before_gate = state.data["rounds"]
        gate_raw = self.report("correctness", "skeptic", "No findings.\n")
        gate_report = state.import_gate_report(
            "gate-reviewer", final_snap, "FRESH", gate_raw,
        )
        result = state.record_gate(final_snap)

        self.assertEqual(gate_report["phase"], "gate")
        self.assertIsNone(gate_report["round"])
        self.assertEqual(gate_report["freshness"], "FRESH")
        self.assertEqual(state.data["rounds"], rounds_before_gate)
        self.assertNotIn(
            gate_report["id"],
            [report_id for item in state.data["rounds"] for report_id in item["report_ids"]],
        )
        self.assertEqual(
            (state.run_dir / gate_report["raw_path"]).read_bytes(), gate_raw,
        )
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["snapshot"], final_snap)
        self.assertEqual(result["base"], base)
        self.assertEqual(result["diff_command"], f"git diff {base} {final_snap}")
        self.assertEqual(result["changed_paths"], ["a.py", "b.py"])
        self.assertEqual(result["test"]["command"], test_command)
        self.assertEqual(result["test"]["status"], "failed")
        self.assertNotEqual(result["test"]["exit_code"], 0)
        self.assertEqual(result["reviewer"]["pair"], "Skeptic@Correctness")
        self.assertEqual(result["reviewer"]["freshness"], "FRESH")
        resolutions = {
            item["finding_id"]: item["status"] for item in result["resolutions"]
        }
        self.assertEqual(resolutions, {first["id"]: "FIXED", second["id"]: "FIXED"})
        self.assertEqual(state.data["gate_result"], result)

        markdown = state.export_markdown()
        self.assertIn("Integration Gate: FAIL", markdown)
        self.assertIn("FRESHNESS: FRESH", markdown)
        self.assertNotIn("Integration Gate: NOT RUN", markdown)
        self.assertNotIn("all fixed", markdown.lower())
        self.assertTrue(markdown.endswith("FIX LOOP COMPLETE — 2 of 2 fixed\n"))

    def passing_test_command(self):
        return f'"{sys.executable}" -B -c "import sys; sys.exit(0)"'

    def changed_fix_state(self, run_id, base, base_snap, snap, test_command=True):
        state = run_state.RunState.initialize(
            self.repo, base, base_snap, run_id=run_id, fix=True,
        )
        if test_command:
            state.record_preflight_test_command(self.passing_test_command())
        report = state.import_report(
            "reviewer-a", 1,
            self.report(
                "correctness", "skeptic",
                "[P1] Authorized defect - a.py:1\n"
                "The defect is demonstrable.\n",
            ),
        )
        finding = state.create_finding(report["observation_ids"])
        state.record_ruling(finding["id"], "correctness", "accepted", "reproduced")
        authorization = state.record_authorization(
            [finding["id"]], ["a.py"], "fix the authorized defect",
        )
        state.record_resolution(
            finding["id"], "FIXED", "fixed and regression-tested", snap,
            authorization_id=authorization["id"], changed_paths=["a.py"],
        )
        return state, finding

    def test_gate_passes_with_reused_reviewer_and_retains_partial_and_open_findings(self):
        base, base_snap = self.commit_base({
            "a.py": "def a():\n    return 0\n",
            "b.py": "def b():\n    return 1\n",
            "c.py": "def c():\n    return 2\n",
        })
        state = run_state.RunState.initialize(
            self.repo, base, base_snap, run_id="gate-partial", fix=True,
        )
        state.record_preflight_test_command(self.passing_test_command())
        round_one = state.import_report(
            "reviewer-a", 1,
            self.report(
                "correctness", "skeptic",
                "[P1] First defect - a.py:1\nFirst evidence.\n"
                "[P1] Second defect - b.py:1\nSecond evidence.\n"
                "[P1] Third defect - c.py:1\nThird evidence.\n",
            ),
        )
        first, second, third = [
            state.create_finding([observation_id])
            for observation_id in round_one["observation_ids"]
        ]
        for finding in (first, second, third):
            state.record_ruling(finding["id"], "correctness", "accepted", "reproduced")

        first_auth = state.record_authorization(
            [first["id"]], ["a.py"], "fix the first defect",
        )
        self.write("a.py", "def a():\n    return 2\n")
        first_snap = self.snapshot()
        state.record_resolution(
            first["id"], "FIXED", "a fixed", first_snap,
            authorization_id=first_auth["id"], changed_paths=["a.py"],
        )
        second_auth = state.record_authorization(
            [second["id"]], ["b.py"], "partially fix the second defect",
        )
        self.write("b.py", "def b():\n    return 3\n")
        final_snap = self.snapshot()
        state.record_resolution(
            second["id"], "PARTIAL", "one case still fails", final_snap,
            authorization_id=second_auth["id"], changed_paths=["b.py"],
        )

        state.import_gate_report(
            "gate-reviewer", final_snap, "REUSED",
            self.report("correctness", "skeptic", "No findings.\n"),
        )
        result = state.record_gate(final_snap)

        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["test"]["status"], "passed")
        self.assertEqual(result["test"]["exit_code"], 0)
        self.assertEqual(result["reviewer"]["freshness"], "REUSED")
        self.assertEqual(result["confirmed_regressions"], [])
        self.assertEqual(
            {item["finding_id"]: item["status"] for item in result["resolutions"]},
            {first["id"]: "FIXED", second["id"]: "PARTIAL", third["id"]: "OPEN"},
        )
        self.assertTrue(
            (state.run_dir / result["test"]["evidence_path"]).is_file()
        )

        markdown = state.export_markdown()
        self.assertIn("Integration Gate: PASS", markdown)
        self.assertIn("FRESHNESS: REUSED", markdown)
        self.assertIn("Resolution: FIXED", markdown)
        self.assertIn("Resolution: PARTIAL", markdown)
        self.assertIn("Resolution: OPEN", markdown)
        for finding in (first, second, third):
            self.assertIn(f"### {finding['id']}", markdown)
        self.assertIn("Axis verdict: FAIL", markdown)
        self.assertNotIn("Integration Gate: NOT RUN", markdown)
        self.assertNotIn("all fixed", markdown.lower())
        self.assertTrue(markdown.endswith("FIX LOOP COMPLETE — 1 of 3 fixed\n"))

    def test_gate_is_incomplete_when_tests_or_reviewer_evidence_is_unavailable(self):
        base, base_snap = self.commit_base({
            "a.py": "def a():\n    return 0\n",
        })
        self.write("a.py", "def a():\n    return 2\n")
        snap = self.snapshot()

        missing_tests, _ = self.changed_fix_state(
            "gate-no-tests", base, base_snap, snap, test_command=False,
        )
        missing_tests.import_gate_report(
            "gate-reviewer", snap, "FRESH",
            self.report("correctness", "skeptic", "No findings.\n"),
        )
        result = missing_tests.record_gate(snap)
        self.assertEqual(result["status"], "INCOMPLETE")
        self.assertEqual(result["test"]["status"], "missing")
        self.assertTrue(any("preflight" in reason for reason in result["reasons"]))
        self.assertIn("Integration Gate: INCOMPLETE", missing_tests.export_markdown())

        timed_out_tests, _ = self.changed_fix_state(
            "gate-test-timeout", base, base_snap, snap,
        )
        timed_out_tests.import_gate_report(
            "gate-reviewer", snap, "FRESH",
            self.report("correctness", "skeptic", "No findings.\n"),
        )
        real_run = subprocess.run

        def timeout_tests(command, *args, **kwargs):
            if isinstance(command, str):
                raise subprocess.TimeoutExpired(command, kwargs.get("timeout", 0.1))
            return real_run(command, *args, **kwargs)

        with mock.patch("run_state.subprocess.run", side_effect=timeout_tests):
            result = timed_out_tests.record_gate(snap)
        self.assertEqual(result["status"], "INCOMPLETE")
        self.assertEqual(result["test"]["status"], "timeout")
        self.assertTrue(any("timed out" in reason for reason in result["reasons"]))

        unlaunchable_tests, _ = self.changed_fix_state(
            "gate-test-unlaunchable", base, base_snap, snap,
        )
        unlaunchable_tests.import_gate_report(
            "gate-reviewer", snap, "FRESH",
            self.report("correctness", "skeptic", "No findings.\n"),
        )

        def unavailable_tests(command, *args, **kwargs):
            if isinstance(command, str):
                raise OSError("test shell unavailable")
            return real_run(command, *args, **kwargs)

        with mock.patch("run_state.subprocess.run", side_effect=unavailable_tests):
            result = unlaunchable_tests.record_gate(snap)
        self.assertEqual(result["status"], "INCOMPLETE")
        self.assertEqual(result["test"]["status"], "missing")
        self.assertTrue(any("unavailable" in reason for reason in result["reasons"]))

        missing_reviewer, _ = self.changed_fix_state(
            "gate-no-reviewer", base, base_snap, snap,
        )
        result = missing_reviewer.record_gate(snap)
        self.assertEqual(result["status"], "INCOMPLETE")
        self.assertEqual(result["test"]["status"], "passed")
        self.assertEqual(result["reviewer"]["status"], "missing")
        self.assertTrue(any("reviewer report" in reason for reason in result["reasons"]))

        timed_out, _ = self.changed_fix_state(
            "gate-timeout", base, base_snap, snap,
        )
        timed_out.record_gate_incomplete(
            "gate-reviewer", snap, "FRESH", "timeout", "300s elapsed",
        )
        result = timed_out.record_gate(snap)
        self.assertEqual(result["status"], "INCOMPLETE")
        self.assertEqual(result["reviewer"]["status"], "incomplete")
        markdown = timed_out.export_markdown()
        self.assertIn("Integration Gate: INCOMPLETE", markdown)
        self.assertIn("FRESHNESS: FRESH", markdown)
        self.assertIn("timeout", markdown)

        malformed, _ = self.changed_fix_state(
            "gate-malformed", base, base_snap, snap,
        )
        malformed_raw = (
            b"AXIS: correctness | LENS: skeptic\n"
            b"COVERED: cumulative\n"
            b"NOT COVERED: none\n"
            b"[P1] malformed entry without location\n"
        )
        report = malformed.import_gate_report(
            "gate-reviewer", snap, "FRESH", malformed_raw,
        )
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(
            (malformed.run_dir / report["raw_path"]).read_bytes(), malformed_raw,
        )
        result = malformed.record_gate(snap)
        self.assertEqual(result["status"], "INCOMPLETE")
        self.assertEqual(result["reviewer"]["status"], "incomplete")

    def test_gate_new_finding_is_ruled_normally_and_fails_without_overwriting_axes(self):
        base, base_snap = self.commit_base({
            "a.py": "def a():\n    return 0\n",
            "spec.py": "VALUE = 1\n",
        })
        state = run_state.RunState.initialize(
            self.repo, base, base_snap, run_id="gate-regression", fix=True,
        )
        state.record_preflight_test_command(self.passing_test_command())
        spec_report = state.import_report(
            "reviewer-spec", 1,
            self.report(
                "spec", "skeptic",
                "[P1] Spec defect - spec.py:1\n"
                "Spec line 4 requires another value.\n",
            ),
        )
        spec_finding = state.create_finding(spec_report["observation_ids"])
        state.record_ruling(spec_finding["id"], "spec", "accepted", "spec quoted")
        standards_report = state.import_report(
            "reviewer-standards", 1,
            self.report(
                "standards", "architect",
                "[P3] Style nit - a.py:1\n"
                "A rejected style observation.\n",
            ),
        )
        standards_finding = state.create_finding(standards_report["observation_ids"])
        state.record_ruling(
            standards_finding["id"], "standards", "rejected", "not a standards defect",
        )
        authorization = state.record_authorization(
            [spec_finding["id"]], ["spec.py"], "fix the spec defect",
        )
        self.write("spec.py", "VALUE = 2\n")
        final_snap = self.snapshot()
        state.record_resolution(
            spec_finding["id"], "FIXED", "spec.py updated", final_snap,
            authorization_id=authorization["id"], changed_paths=["spec.py"],
        )
        markdown_before = state.export_markdown()

        gate_report = state.import_gate_report(
            "gate-reviewer", final_snap, "FRESH",
            self.report(
                "correctness", "skeptic",
                "[P1] Interaction regression - a.py:1\n"
                "The combined change breaks the interaction.\n",
            ),
        )
        rounds_before_gate = state.data["rounds"]
        observation_id = gate_report["observation_ids"][0]
        observation = next(
            item for item in state.data["observations"] if item["id"] == observation_id
        )
        self.assertEqual(observation["phase"], "gate")
        self.assertIsNone(observation["round"])

        unassociated = state.record_gate(final_snap)
        self.assertEqual(unassociated["status"], "INCOMPLETE")
        self.assertTrue(any("not associated" in reason for reason in unassociated["reasons"]))

        gate_finding = state.create_finding([observation_id])
        unruled = state.record_gate(final_snap)
        self.assertEqual(unruled["status"], "INCOMPLETE")
        self.assertTrue(any("ruling" in reason for reason in unruled["reasons"]))

        state.record_ruling(
            gate_finding["id"], "correctness", "accepted", "reproduced by hand",
        )
        result = state.record_gate(final_snap)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["test"]["status"], "passed")
        self.assertEqual(result["confirmed_regressions"], [gate_finding["id"]])
        self.assertEqual(state.data["rounds"], rounds_before_gate)
        self.assertEqual(
            {item["finding_id"]: item["status"] for item in result["resolutions"]},
            {
                gate_finding["id"]: "OPEN",
                spec_finding["id"]: "FIXED",
            },
        )

        markdown_after = state.export_markdown()
        self.assertIn(f"### {gate_finding['id']}", markdown_after)
        self.assertIn("Ruling: ACCEPTED", markdown_after)
        self.assertIn("Integration Gate: FAIL", markdown_after)
        self.assertIn("FRESHNESS: FRESH", markdown_after)
        for header in ("## Spec", "## Standards"):
            before_section = markdown_before[
                markdown_before.index(header):
                markdown_before.index("\n## ", markdown_before.index(header) + 1)
            ]
            after_section = markdown_after[
                markdown_after.index(header):
                markdown_after.index("\n## ", markdown_after.index(header) + 1)
            ]
            self.assertEqual(after_section, before_section)

    def test_gate_validates_reviewer_pair_freshness_and_snapshot(self):
        base, base_snap = self.commit_base({
            "a.py": "def a():\n    return 0\n",
        })
        state = run_state.RunState.initialize(
            self.repo, base, base_snap, run_id="gate-validation", fix=True,
        )
        state.record_preflight_test_command(self.passing_test_command())
        with self.assertRaisesRegex(ValueError, "existing git tree"):
            state.import_gate_report(
                "gate-reviewer", "forged-gate-snapshot", "FRESH",
                self.report("correctness", "skeptic", "No findings.\n"),
            )
        with self.assertRaisesRegex(ValueError, "existing git tree"):
            state.record_gate_incomplete(
                "gate-reviewer", "forged-gate-snapshot", "FRESH",
                "timeout", "timed out",
            )
        with self.assertRaisesRegex(ValueError, "requires changed code"):
            state.record_gate(base_snap)
        with self.assertRaisesRegex(ValueError, "Skeptic@Correctness"):
            state.import_gate_report(
                "gate-reviewer", base_snap, "FRESH",
                self.report(
                    "spec", "skeptic",
                    "[P1] Wrong axis - a.py:1\nEvidence.\n",
                ),
            )
        with self.assertRaisesRegex(ValueError, "freshness"):
            state.import_gate_report(
                "gate-reviewer", base_snap, "STALE",
                self.report("correctness", "skeptic", "No findings.\n"),
            )

        report = state.import_report(
            "reviewer-a", 1,
            self.report(
                "correctness", "skeptic",
                "[P1] Defect - a.py:1\nEvidence.\n",
            ),
        )
        finding = state.create_finding(report["observation_ids"])
        state.record_ruling(finding["id"], "correctness", "accepted", "reproduced")
        authorization = state.record_authorization(
            [finding["id"]], ["a.py"], "fix the defect",
        )
        self.write("a.py", "def a():\n    return 2\n")
        snap = self.snapshot()
        state.record_resolution(
            finding["id"], "FIXED", "fixed", snap,
            authorization_id=authorization["id"], changed_paths=["a.py"],
        )
        with self.assertRaisesRegex(ValueError, "latest recorded code snapshot"):
            state.record_gate(base_snap)

    def gate_ready_state(self, run_id):
        base, base_snap = self.commit_base({
            "a.py": "def a():\n    return 0\n",
            "b.py": "def b():\n    return 1\n",
        })
        state = run_state.RunState.initialize(
            self.repo, base, base_snap, run_id=run_id, fix=True,
        )
        state.record_preflight_test_command(self.passing_test_command())
        report = state.import_report(
            "reviewer-a", 1,
            self.report(
                "correctness", "skeptic",
                "[P1] Defect - a.py:1\nEvidence.\n",
            ),
        )
        finding = state.create_finding(report["observation_ids"])
        state.record_ruling(finding["id"], "correctness", "accepted", "reproduced")
        authorization = state.record_authorization(
            [finding["id"]], ["a.py"], "fix the authorized defect",
        )
        self.write("a.py", "def a():\n    return 2\n")
        snap = self.snapshot()
        state.record_resolution(
            finding["id"], "FIXED", "fixed and regression-tested", snap,
            authorization_id=authorization["id"], changed_paths=["a.py"],
        )
        return state, finding, snap, base, base_snap

    def test_any_resolution_with_different_snapshot_invalidates_gate_including_open(self):
        state, finding, first_snap, base, base_snap = self.gate_ready_state(
            "gate-open-invalidation",
        )
        second = state.create_finding(state.import_report(
            "reviewer-b", 1,
            self.report(
                "correctness", "skeptic",
                "[P1] Second defect - b.py:1\nSecond evidence.\n",
            ),
        )["observation_ids"])
        state.record_ruling(second["id"], "correctness", "accepted", "reproduced")
        state.import_gate_report(
            "gate-reviewer", first_snap, "FRESH",
            self.report("correctness", "skeptic", "No findings.\n"),
        )
        passed = state.record_gate(first_snap)
        self.assertEqual("PASS", passed["status"])

        # Reopening at the same snapshot keeps the gate result; a different
        # real snapshot invalidates it even for an OPEN resolution.
        state.record_resolution(
            second["id"], "OPEN", "still open at the same snapshot", first_snap,
        )
        self.assertEqual("PASS", state.data["gate_result"]["status"])
        reopened = state.record_resolution(
            second["id"], "OPEN", "reopened at a different snapshot", base_snap,
        )
        self.assertEqual("OPEN", reopened["status"])
        invalidated = state.data["gate_result"]
        self.assertEqual("NOT RUN", invalidated["status"])
        self.assertEqual("PASS", invalidated["invalidated"]["previous_status"])
        self.assertEqual(first_snap, invalidated["invalidated"]["previous_snapshot"])
        self.assertEqual(base_snap, invalidated["invalidated"]["snapshot"])
        markdown = state.export_markdown()
        self.assertIn("Integration Gate: NOT RUN", markdown)
        self.assertIn("invalidated", markdown)
        self.assertNotIn("Integration Gate: PASS", markdown)

    def test_later_fix_snapshot_invalidates_gate_result_and_allows_regate(self):
        state, first, first_snap, base, base_snap = self.gate_ready_state(
            "gate-code-invalidation",
        )
        second = state.create_finding(state.import_report(
            "reviewer-a", 1,
            self.report(
                "correctness", "skeptic",
                "[P1] Second defect - b.py:1\nSecond evidence.\n",
            ),
        )["observation_ids"])
        state.record_ruling(second["id"], "correctness", "accepted", "reproduced")
        state.import_gate_report(
            "gate-reviewer", first_snap, "FRESH",
            self.report("correctness", "skeptic", "No findings.\n"),
        )
        passed = state.record_gate(first_snap)
        self.assertEqual("PASS", passed["status"])

        second_auth = state.record_authorization(
            [second["id"]], ["b.py"], "fix the second defect",
        )
        self.write("b.py", "def b():\n    return 2\n")
        second_snap = self.snapshot()
        self.assertNotEqual(second_snap, first_snap)
        state.record_resolution(
            second["id"], "FIXED", "b fixed", second_snap,
            authorization_id=second_auth["id"], changed_paths=["b.py"],
        )
        invalidated = state.data["gate_result"]
        self.assertEqual("NOT RUN", invalidated["status"])
        self.assertEqual("PASS", invalidated["invalidated"]["previous_status"])
        self.assertEqual(first_snap, invalidated["invalidated"]["previous_snapshot"])
        self.assertEqual(second_snap, invalidated["invalidated"]["snapshot"])
        markdown = state.export_markdown()
        self.assertIn("Integration Gate: NOT RUN", markdown)
        self.assertIn("invalidated", markdown)
        self.assertNotIn("Integration Gate: PASS", markdown)

        state.import_gate_report(
            "gate-reviewer", second_snap, "REUSED",
            self.report("correctness", "skeptic", "No findings.\n"),
        )
        regated = state.record_gate(second_snap)
        self.assertEqual("PASS", regated["status"])
        self.assertEqual("REUSED", regated["reviewer"]["freshness"])
        self.assertNotIn("invalidated", state.data["gate_result"])
        self.assertIn("Integration Gate: PASS", state.export_markdown())
        loaded = run_state.RunState.load(state.run_dir)
        self.assertEqual(loaded.data["gate_result"], state.data["gate_result"])

    def test_unrecorded_worktree_edits_invalidate_gate_on_export_and_gate_check(self):
        state, finding, snap, base, base_snap = self.gate_ready_state(
            "gate-unrecorded-export",
        )
        state.import_gate_report(
            "gate-reviewer", snap, "FRESH",
            self.report("correctness", "skeptic", "No findings.\n"),
        )
        passed = state.record_gate(snap)
        self.assertEqual("PASS", passed["status"])

        # An unrecorded edit in the actual working tree stale-nests the PASS.
        self.write("a.py", "def a():\n    return 99\n")
        markdown = state.export_markdown()
        self.assertIn("Integration Gate: NOT RUN", markdown)
        self.assertIn("invalidated", markdown)
        self.assertNotIn("Integration Gate: PASS", markdown)
        self.assertEqual("NOT RUN", state.data["gate_result"]["status"])
        self.assertIn("working tree changed", state.data["gate_result"]["invalidated"]["reason"])
        reloaded = run_state.RunState.load(state.run_dir)
        self.assertEqual("NOT RUN", reloaded.data["gate_result"]["status"])

        state2, _finding2, snap2, _base2, _base_snap2 = self.gate_ready_state(
            "gate-unrecorded-check",
        )
        state2.import_gate_report(
            "gate-reviewer", snap2, "FRESH",
            self.report("correctness", "skeptic", "No findings.\n"),
        )
        self.assertEqual("PASS", state2.record_gate(snap2)["status"])
        self.write("a.py", "def a():\n    return 77\n")
        result = state2.record_gate(snap2)
        self.assertEqual("INCOMPLETE", result["status"])
        self.assertTrue(any(
            "working tree" in reason for reason in result["reasons"]
        ))

    def test_gate_clean_later_report_cannot_hide_earlier_confirmed_regression(self):
        state, _finding, snap, _base, _base_snap = self.gate_ready_state(
            "gate-multiple-reports",
        )
        regression = state.import_gate_report(
            "gate-reviewer", snap, "FRESH",
            self.report(
                "correctness", "skeptic",
                "[P1] Interaction regression - a.py:1\nCombined change is broken.\n",
            ),
        )
        gate_finding = state.create_finding(regression["observation_ids"])
        state.record_ruling(
            gate_finding["id"], "correctness", "accepted", "reproduced",
        )
        clean = state.import_gate_report(
            "gate-reviewer-2", snap, "FRESH",
            self.report("correctness", "skeptic", "No findings.\n"),
        )
        result = state.record_gate(snap)
        self.assertEqual("FAIL", result["status"])
        self.assertIn(gate_finding["id"], result["confirmed_regressions"])
        self.assertIn(regression["id"], result["reviewer"]["report_ids"])
        self.assertIn(clean["id"], result["reviewer"]["report_ids"])
        self.assertTrue(any(
            gate_finding["id"] in reason for reason in result["reasons"]
        ))

    def test_gate_allows_original_reviewed_change_beyond_fix_authorizations(self):
        base, base_snap = self.commit_base({
            "a.py": "def a():\n    return 0\n",
            "b.py": "def b():\n    return 1\n",
        })
        # The original reviewed tree already changes b.py; fixes only touch a.py.
        self.write("b.py", "def b():\n    return 10\n")
        original_snapshot = self.snapshot()
        state = run_state.RunState.initialize(
            self.repo, base, original_snapshot, run_id="gate-original-diff", fix=True,
        )
        state.record_preflight_test_command(self.passing_test_command())
        report = state.import_report(
            "reviewer-a", 1,
            self.report(
                "correctness", "skeptic",
                "[P1] Defect - a.py:1\nEvidence.\n",
            ),
        )
        finding = state.create_finding(report["observation_ids"])
        state.record_ruling(finding["id"], "correctness", "accepted", "reproduced")
        authorization = state.record_authorization(
            [finding["id"]], ["a.py"], "fix a.py only",
        )
        self.write("a.py", "def a():\n    return 2\n")
        final_snap = self.snapshot()
        state.record_resolution(
            finding["id"], "FIXED", "a fixed", final_snap,
            authorization_id=authorization["id"], changed_paths=["a.py"],
        )
        state.import_gate_report(
            "gate-reviewer", final_snap, "FRESH",
            self.report("correctness", "skeptic", "No findings.\n"),
        )
        result = state.record_gate(final_snap)
        self.assertEqual("PASS", result["status"])
        self.assertEqual(["a.py", "b.py"], result["changed_paths"])

    def test_gate_reproducing_previously_fixed_finding_is_confirmed_regression(self):
        state, finding, snap, _base, _base_snap = self.gate_ready_state(
            "gate-fixed-reproduced",
        )
        gate_report = state.import_gate_report(
            "gate-reviewer", snap, "FRESH",
            self.report(
                "correctness", "skeptic",
                "[P1] Fixed defect returned - a.py:1\n"
                "The previously fixed defect reproduces in the cumulative diff.\n",
            ),
        )
        observation_id = gate_report["observation_ids"][0]
        state.associate(finding["id"], [observation_id])
        result = state.record_gate(snap)
        self.assertEqual("FAIL", result["status"])
        self.assertIn(finding["id"], result["confirmed_regressions"])
        resolutions = {
            item["finding_id"]: item["status"] for item in result["resolutions"]
        }
        self.assertEqual("FIXED", resolutions[finding["id"]])

    def test_gate_cli_persists_and_exports_result(self):
        base, base_snap = self.commit_base({
            "a.py": "def a():\n    return 0\n",
        })
        self.write("a.py", "def a():\n    return 2\n")
        snap = self.snapshot()
        script = SCRIPTS / "run_state.py"

        def cli(*arguments):
            return subprocess.run(
                (sys.executable, str(script), *map(str, arguments)),
                cwd=self.repo, check=True, capture_output=True, text=True,
            )

        run_dir = Path(cli(
            "init", "--repo", self.repo, "--base", base,
            "--snapshot", base_snap, "--run-id", "cli-gate", "--fix",
        ).stdout.strip())
        preflight = json.loads(cli(
            "preflight", "--run-dir", run_dir,
            "--test-command", self.passing_test_command(),
        ).stdout)
        self.assertEqual(preflight["test_command"], self.passing_test_command())
        report_file = Path(self.temp.name) / "round1.md"
        report_file.write_bytes(
            self.report(
                "correctness", "skeptic",
                "[P1] Defect - a.py:1\nEvidence.\n",
            )
        )
        imported = json.loads(cli(
            "import-report", "--run-dir", run_dir, "--reviewer", "reviewer-a",
            "--round", 1, "--report", report_file,
        ).stdout)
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
            "--path", "a.py", "--intent", "fix the defect",
        ).stdout)
        cli(
            "resolve", "--run-dir", run_dir, "--finding", finding["id"],
            "--status", "FIXED", "--evidence", "fixed", "--snapshot", snap,
            "--authorization", authorization["id"], "--changed-path", "a.py",
        )
        gate_report_file = Path(self.temp.name) / "gate.md"
        gate_report_file.write_bytes(
            self.report("correctness", "skeptic", "No findings.\n")
        )
        gate_report = json.loads(cli(
            "import-gate-report", "--run-dir", run_dir, "--reviewer", "gate-reviewer",
            "--snapshot", snap, "--freshness", "FRESH",
            "--report", gate_report_file,
        ).stdout)
        self.assertEqual(gate_report["phase"], "gate")
        gate = json.loads(cli(
            "gate", "--run-dir", run_dir, "--snapshot", snap,
        ).stdout)
        self.assertEqual(gate["status"], "PASS")
        self.assertEqual(gate["changed_paths"], ["a.py"])
        markdown_path = run_dir / "report.md"
        cli(
            "export", "--run-dir", run_dir, "--format", "markdown",
            "--output", markdown_path,
        )
        markdown = markdown_path.read_text(encoding="utf-8")
        self.assertIn("Integration Gate: PASS", markdown)
        self.assertIn("FRESHNESS: FRESH", markdown)


class IntegrationGateProtocolTests(unittest.TestCase):
    def test_skill_and_task_packet_wire_the_gate_protocol(self):
        skill = (
            ROOT / "skills" / "cross-review" / "SKILL.md"
        ).read_text(encoding="utf-8")
        packet = (
            ROOT / "skills" / "cross-review" / "references" / "task-packet.md"
        ).read_text(encoding="utf-8")

        for token in (
            "## 9. Integration Gate",
            "separate phase, not a Round or Axis",
            'git diff "$BASE" "$FINAL_SNAP"',
            "complete preflight-verified project test command",
            "Targeted tests may supplement but never replace",
            "FRESHNESS: FRESH",
            "FRESHNESS: REUSED",
            "Skeptic@Correctness",
            "PASS",
            "FAIL",
            "INCOMPLETE",
            "NOT RUN",
            "run_state.py preflight",
            "run_state.py import-gate-report",
            "run_state.py gate",
            "invalidates",
            "normal round under the appropriate axis",
        ):
            self.assertIn(token, skill)
        self.assertNotIn("all fixed", skill.lower())

        for token in (
            "Integration Gate",
            "git diff <BASE> <FINAL_SNAP>",
            "complete preflight-verified test command",
            "Targeted tests may supplement but never replace",
            "FRESHNESS: FRESH",
            "FRESHNESS: REUSED",
            "Skeptic@Correctness",
            "interaction regression",
            "New findings enter a normal round under the appropriate axis",
            "AXIS: correctness | LENS: skeptic",
        ):
            self.assertIn(token, packet)


if __name__ == "__main__":
    unittest.main(verbosity=2)
