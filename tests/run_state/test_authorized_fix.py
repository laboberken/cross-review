"""Acceptance scenarios 5 and 6: review-only and explicitly authorized fixes."""

from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
import uuid


ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "skills" / "cross-review" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import run_state  # noqa: E402


class AuthorizedFixTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="cr-authorized-fix-")
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name) / "repo"
        self.repo.mkdir()
        self.git("init", "-q", ".")
        self.git("config", "user.email", "authorized@example.invalid")
        self.git("config", "user.name", "authorized-fixture")
        self.base_files = {
            "orders.py": "def total():\n    return 0\n",
            "billing.py": "def refund():\n    return 0\n",
        }
        for name, text in self.base_files.items():
            self.write(name, text)
        self.git("add", "-A")
        self.git("commit", "-qm", "base")
        self.base = self.git("rev-parse", "HEAD")
        self.snap = self.snapshot()

    def git(self, *arguments):
        return subprocess.run(
            ("git",) + arguments, cwd=self.repo, check=True,
            capture_output=True, text=True,
        ).stdout.strip()

    def write(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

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
            index.unlink(missing_ok=True)

    def initialize(self, run_id="authorized-fix-run", **kwargs):
        return run_state.RunState.initialize(
            self.repo, self.base, self.snap, run_id=run_id, **kwargs,
        )

    def accepted_finding(self, state, title, reviewer="reviewer-a"):
        report = state.import_report(
            reviewer, 1,
            (
                "AXIS: correctness | LENS: skeptic\n"
                "COVERED: authorized changes\n"
                "NOT COVERED: none\n"
                f"[P1] {title} - orders.py:3\n"
                "A demonstrated defect.\n"
            ).encode("utf-8"),
        )
        finding = state.create_finding(report["observation_ids"])
        state.record_ruling(finding["id"], "correctness", "accepted", "reproduced")
        return finding

    def test_default_mode_exports_review_complete_without_all_fixed(self):
        state = self.initialize()

        self.assertEqual(state.data["mode"], "review-only")
        markdown = state.export_markdown()
        self.assertIn("Integration Gate: NOT RUN", markdown)
        self.assertTrue(markdown.endswith("REVIEW COMPLETE\n"), markdown)
        self.assertNotIn("FIX LOOP COMPLETE", markdown)
        self.assertNotIn("all fixed", markdown.lower())

    def test_review_only_report_retains_accepted_deferred_and_incomplete_states(self):
        state = self.initialize("review-only-states")
        accepted = self.accepted_finding(state, "Accepted defect")
        deferred = self.accepted_finding(state, "Deferred defect", reviewer="reviewer-b")
        state.record_ruling(
            deferred["id"], "correctness", "deferred", "needs a product decision",
        )
        state.record_incomplete(
            "reviewer-timeout", 1, "spec", "skeptic", "timeout", "30s elapsed",
        )

        markdown = state.export_markdown()
        self.assertIn(f"### {accepted['id']}", markdown)
        self.assertIn("Accepted findings: 1", markdown)
        self.assertIn("Deferred findings: 1", markdown)
        self.assertIn("Incomplete reports: 1", markdown)
        self.assertIn("Ruling: DEFERRED", markdown)
        self.assertIn("Resolution: OPEN", markdown)
        self.assertIn("Coverage: INCOMPLETE", markdown)
        self.assertIn("Axis verdict: INCOMPLETE", markdown)
        self.assertTrue(markdown.endswith("REVIEW COMPLETE\n"))
        self.assertNotIn("all fixed", markdown.lower())

    def test_default_and_fix_without_selection_leave_source_unchanged(self):
        source = self.repo / "orders.py"
        before = source.read_bytes()
        snap = self.snapshot()
        status_before = subprocess.run(
            ("git", "status", "--porcelain"), cwd=self.repo, check=True,
            capture_output=True, text=True,
        ).stdout

        for run_id, fix in (("default-run", False), ("unselected-fix-run", True)):
            with self.subTest(run_id=run_id):
                command = [
                    sys.executable, str(SCRIPTS / "run_state.py"), "init",
                    "--repo", str(self.repo), "--base", self.base,
                    "--snapshot", snap, "--run-id", run_id,
                ]
                if fix:
                    command.append("--fix")
                initialized = subprocess.run(
                    command, check=True, capture_output=True, text=True,
                )
                state = run_state.RunState.load(Path(initialized.stdout.strip()))
                self.assertEqual(
                    state.data["mode"], "review-fix" if fix else "review-only",
                )
                self.assertEqual(state.data["authorizations"], [])
                self.assertTrue(state.export_markdown().endswith("REVIEW COMPLETE\n"))
                self.assertEqual(source.read_bytes(), before)
                status_after = subprocess.run(
                    ("git", "status", "--porcelain"), cwd=self.repo, check=True,
                    capture_output=True, text=True,
                ).stdout
                self.assertEqual(status_after, status_before)

    def test_fix_resolution_requires_selection_and_stays_within_authorized_paths(self):
        review_only = self.initialize("review-only-selection")
        review_only_finding = self.accepted_finding(review_only, "Review-only defect")
        with self.assertRaisesRegex(ValueError, "review-fix"):
            review_only.record_authorization(
                [review_only_finding["id"]], ["orders.py"], "fix the defect",
            )
        with self.assertRaisesRegex(ValueError, "review-only"):
            review_only.record_resolution(
                review_only_finding["id"], "FIXED", "unauthorized edit", self.snap,
            )
        opened = review_only.record_resolution(
            review_only_finding["id"], "OPEN", "awaiting authorization", self.snap,
        )
        self.assertEqual(opened["status"], "OPEN")

        state = self.initialize("scoped-fix", fix=True)
        selected = self.accepted_finding(state, "Selected defect")
        later = self.accepted_finding(state, "Later defect", reviewer="reviewer-b")
        authorization = state.record_authorization(
            [selected["id"]], ["orders.py"], "fix only the selected defect",
        )

        with self.assertRaisesRegex(ValueError, "authorization"):
            state.record_resolution(
                selected["id"], "FIXED", "missing selection", self.snap,
            )
        with self.assertRaisesRegex(ValueError, "changed paths are required"):
            state.record_resolution(
                selected["id"], "FIXED", "unrecorded scope", self.snap,
                authorization_id=authorization["id"],
            )
        self.write("billing.py", "def refund():\n    return 1\n")
        billing_snap = self.snapshot()
        with self.assertRaisesRegex(ValueError, "outside authorized paths"):
            state.record_resolution(
                selected["id"], "FIXED", "expanded scope", billing_snap,
                authorization_id=authorization["id"], changed_paths=["billing.py"],
            )
        with self.assertRaisesRegex(ValueError, "not authorized"):
            state.record_resolution(
                later["id"], "FIXED", "later finding", billing_snap,
                authorization_id=authorization["id"], changed_paths=["billing.py"],
            )
        with self.assertRaisesRegex(ValueError, "actual snapshot diff"):
            state.record_resolution(
                selected["id"], "FIXED", "lying changed paths", billing_snap,
                authorization_id=authorization["id"], changed_paths=["orders.py"],
            )

        self.write("billing.py", self.base_files["billing.py"])
        self.write("orders.py", "def total():\n    return 1\n")
        fixed_snap = self.snapshot()
        resolved = state.record_resolution(
            selected["id"], "FIXED", "regression test passes", fixed_snap,
            authorization_id=authorization["id"], changed_paths=["orders.py"],
        )
        self.assertEqual(resolved["status"], "FIXED")
        self.assertEqual(resolved["authorization_id"], authorization["id"])
        self.assertEqual(resolved["changed_paths"], ["orders.py"])
        self.assertEqual(resolved["snapshot"], fixed_snap)

    def test_snapshot_validation_and_real_changed_paths_require_new_authorization(self):
        with self.assertRaisesRegex(ValueError, "existing git tree"):
            run_state.RunState.initialize(
                self.repo, "forged-base", self.snap, run_id="forged-base-init",
            )
        with self.assertRaisesRegex(ValueError, "existing git tree"):
            run_state.RunState.initialize(
                self.repo, self.base, "orders.py", run_id="forged-snap-init",
            )

        state = self.initialize("strict-scope", fix=True)
        finding = self.accepted_finding(state, "Strict scope defect")
        authorization = state.record_authorization(
            [finding["id"]], ["orders.py"], "fix only orders.py",
        )
        with self.assertRaisesRegex(ValueError, "existing git tree"):
            state.record_resolution(
                finding["id"], "FIXED", "forged snapshot", "fixed-tree",
                authorization_id=authorization["id"], changed_paths=["orders.py"],
            )

        self.write("billing.py", "def refund():\n    return 1\n")
        billing_snap = self.snapshot()
        with self.assertRaisesRegex(ValueError, "actual snapshot diff"):
            state.record_resolution(
                finding["id"], "FIXED", "path mismatch", billing_snap,
                authorization_id=authorization["id"], changed_paths=["orders.py"],
            )
        with self.assertRaisesRegex(ValueError, "outside authorized paths"):
            state.record_resolution(
                finding["id"], "FIXED", "unauthorized path", billing_snap,
                authorization_id=authorization["id"], changed_paths=["billing.py"],
            )
        self.assertEqual(
            ["OPEN"], [item["status"] for item in state.data["resolutions"]],
        )
        self.assertEqual(self.snap, state.data["resolutions"][0]["snapshot"])
        self.assertEqual(self.snap, state.data["current_snapshot"])

        expanded = state.record_authorization(
            [finding["id"]], ["orders.py", "billing.py"],
            "fix orders.py and billing.py",
        )
        self.assertNotEqual(authorization["id"], expanded["id"])
        resolved = state.record_resolution(
            finding["id"], "PARTIAL", "billing changed under new scope", billing_snap,
            authorization_id=expanded["id"], changed_paths=["billing.py"],
        )
        self.assertEqual("PARTIAL", resolved["status"])
        self.assertEqual("billing.py", resolved["changed_paths"][0])

    def test_partial_fix_reports_progress_and_leaves_unselected_findings_open(self):
        state = self.initialize("partial-fix", fix=True)
        selected = self.accepted_finding(state, "Selected defect")
        unselected = self.accepted_finding(state, "Unselected defect", reviewer="reviewer-b")
        authorization = state.record_authorization(
            [selected["id"]], ["orders.py"], "fix only the selected defect",
        )

        self.write("orders.py", "def total():\n    return 1\n")
        partial_snap = self.snapshot()
        state.record_resolution(
            selected["id"], "PARTIAL", "one reproduced case remains", partial_snap,
            authorization_id=authorization["id"], changed_paths=["orders.py"],
        )
        partial = state.export_markdown()
        self.assertTrue(partial.endswith("FIX LOOP COMPLETE — 0 of 2 fixed\n"), partial)
        self.assertIn("Resolution: PARTIAL", partial)

        self.write("orders.py", "def total():\n    return 2\n")
        fixed_snap = self.snapshot()
        state.record_resolution(
            selected["id"], "FIXED", "all reproduced cases pass", fixed_snap,
            authorization_id=authorization["id"], changed_paths=["orders.py"],
        )
        markdown = state.export_markdown()
        self.assertTrue(markdown.endswith("FIX LOOP COMPLETE — 1 of 2 fixed\n"), markdown)
        self.assertIn("Integration Gate: NOT RUN", markdown)
        self.assertIn("Resolution: FIXED", markdown)
        self.assertIn("Resolution: OPEN", markdown)
        self.assertNotIn("REVIEW COMPLETE", markdown)
        self.assertNotIn("all fixed", markdown.lower())
        resolutions = {item["finding_id"]: item for item in state.data["resolutions"]}
        self.assertEqual(resolutions[unselected["id"]]["status"], "OPEN")
        self.assertIsNone(resolutions[unselected["id"]]["authorization_id"])


class ControllerProtocolTests(unittest.TestCase):
    def test_command_and_skill_wire_safe_review_fix_protocol(self):
        command = (
            ROOT / "skills" / "cross-review" / "commands" / "cross-review.md"
        ).read_text(encoding="utf-8")
        skill = (ROOT / "skills" / "cross-review" / "SKILL.md").read_text(encoding="utf-8")

        self.assertIn("review-only", command)
        self.assertIn("--fix", command)
        self.assertNotIn("--fix-all", command)
        self.assertIn("run_state.py", skill)
        self.assertIn("REVIEW COMPLETE", skill)
        self.assertIn("FIX LOOP COMPLETE — X of Y fixed", skill)
        self.assertIn("No selection, no interaction, or unclear scope means no code changes.", skill)
        self.assertIn("--authorization", skill)
        self.assertIn("--changed-path", skill)
        self.assertNotIn("all fixed", skill.lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)
