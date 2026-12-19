"""Live-baseline policy tests use doubles and captured bytes, never model calls."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[2]
EVALUATION = ROOT / "evaluation"
sys.path.insert(0, str(EVALUATION))

import corpus  # noqa: E402
import live_baseline  # noqa: E402


class LiveBaselineTests(unittest.TestCase):
    def test_unauthenticated_selected_cli_is_not_run_with_real_reason(self):
        reviewer = {
            "name": "cross-correctness", "family": "deepseek", "cli": "codex",
            "provider": "custom", "model": "deepseek-v4.1-flash", "variant": None,
        }
        config = {
            "comparison_id": "test-comparison", "repetitions": 3,
            "panels": [{
                "id": "cross-model", "role": "primary",
                "controller": {"name": "test-controller"},
                "intent": "case.intent", "scope": "git diff <BASE> <SNAP>", "packet": "packet-v1",
                "axes_lenses": [{"axis": "correctness", "lens": "skeptic"}],
                "reviewers": [reviewer],
            }],
        }
        case = corpus.load_case(EVALUATION / "cases" / "money-rounding")
        calls = []

        def fake_run(argv, **kwargs):
            calls.append(tuple(argv))
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr="Not logged in\n")

        with tempfile.TemporaryDirectory(prefix="cr-live-policy-") as temp:
            output = Path(temp) / "baseline"
            summary = live_baseline.run_baseline(
                config, [case], output, execute=True,
                which=lambda name: "C:/tools/codex.exe", subprocess_run=fake_run,
            )
            markdown = (output / "baseline.md").read_text(encoding="utf-8")
            persisted = json.loads((output / "baseline.json").read_text(encoding="utf-8"))

        self.assertEqual(3, len(summary["runs"]))
        self.assertEqual({"NOT RUN"}, {run["status"] for run in summary["runs"]})
        for run in summary["runs"]:
            self.assertIn("authentication", run["reason"])
            self.assertIn("Not logged in", run["reason"])
            self.assertIsNone(run["run_dir"])
        self.assertEqual(3, len(calls))
        self.assertTrue(all(call[0].endswith("codex.exe") for call in calls))
        self.assertTrue(all(call[1:3] == ("login", "status") for call in calls))
        self.assertIn("NOT RUN", markdown)
        self.assertEqual(summary, persisted)

    def test_selected_cli_missing_from_path_is_not_run_without_probing(self):
        reviewer = {
            "name": "cross-correctness", "family": "deepseek", "cli": "codex",
            "provider": "custom", "model": "deepseek-v4.1-flash", "variant": None,
        }
        config = {
            "comparison_id": "test-comparison", "repetitions": 3,
            "panels": [{
                "id": "cross-model", "role": "primary",
                "controller": {"name": "test-controller"},
                "intent": "case.intent", "scope": "git diff <BASE> <SNAP>", "packet": "packet-v1",
                "axes_lenses": [{"axis": "correctness", "lens": "skeptic"}],
                "reviewers": [reviewer],
            }],
        }
        case = corpus.load_case(EVALUATION / "cases" / "money-rounding")

        def forbidden(*args, **kwargs):
            raise AssertionError("a missing CLI must not be launched or probed")

        with tempfile.TemporaryDirectory(prefix="cr-live-missing-") as temp:
            output = Path(temp) / "baseline"
            summary = live_baseline.run_baseline(
                config, [case], output, execute=True,
                which=lambda name: None, subprocess_run=forbidden,
            )
            self.assertFalse(list(output.rglob("run.json")))

        self.assertEqual(3, len(summary["runs"]))
        self.assertEqual({"NOT RUN"}, {run["status"] for run in summary["runs"]})
        for run in summary["runs"]:
            self.assertIn("CLI not found on PATH: codex", run["reason"])
            self.assertIsNone(run["run_dir"])

    def test_zero_execute_repetitions_is_rejected_without_invoking_a_cli(self):
        reviewer = {
            "name": "baseline", "family": "moonshot", "cli": "opencode",
            "provider": "opencode-go", "model": "kimi-k3.1-pro", "variant": None,
        }
        config = {
            "comparison_id": "test-comparison", "repetitions": 3,
            "panels": [{
                "id": "single", "role": "cost-baseline", "controller": {"name": "test-controller"},
                "intent": "case.intent", "scope": "git diff <BASE> <SNAP>", "packet": "packet-v1",
                "axes_lenses": [{"axis": "correctness", "lens": "skeptic"}], "reviewers": [reviewer],
            }],
        }
        case = corpus.load_case(EVALUATION / "cases" / "clean-money-ceiling")

        def forbidden(*args, **kwargs):
            raise AssertionError("zero repetitions must not launch a CLI")

        with tempfile.TemporaryDirectory(prefix="cr-live-zero-") as temp:
            with self.assertRaisesRegex(ValueError, "between one"):
                live_baseline.run_baseline(
                    config, [case], Path(temp) / "baseline", execute=True,
                    which=forbidden, subprocess_run=forbidden,
                    execute_repetitions=0,
                )

    def test_plan_without_execute_does_not_probe_or_create_run_json(self):
        reviewer = {
            "name": "baseline", "family": "moonshot", "cli": "opencode",
            "provider": "opencode-go", "model": "kimi-k3.1-pro", "variant": None,
        }
        config = {
            "comparison_id": "test-comparison", "repetitions": 3,
            "panels": [{
                "id": "single", "role": "cost-baseline", "controller": {"name": "test-controller"},
                "intent": "case.intent", "scope": "git diff <BASE> <SNAP>", "packet": "packet-v1",
                "axes_lenses": [{"axis": "correctness", "lens": "skeptic"}], "reviewers": [reviewer],
            }],
        }
        case = corpus.load_case(EVALUATION / "cases" / "clean-money-ceiling")

        def forbidden(*args, **kwargs):
            raise AssertionError("a dry plan must not invoke a CLI")

        with tempfile.TemporaryDirectory(prefix="cr-live-plan-") as temp:
            output = Path(temp) / "baseline"
            summary = live_baseline.run_baseline(
                config, [case], output, execute=False,
                which=forbidden, subprocess_run=forbidden,
            )
            self.assertFalse(list(output.rglob("run.json")))

        self.assertEqual(3, len(summary["runs"]))
        self.assertEqual({"NOT RUN"}, {run["status"] for run in summary["runs"]})
        self.assertTrue(all("execution not requested" in run["reason"] for run in summary["runs"]))

    def test_executed_reviewer_persists_t1_state_t2_identity_and_not_run_scoring(self):
        reviewer = {
            "name": "baseline", "family": "moonshot", "cli": "opencode",
            "provider": "opencode-go", "model": "kimi-k3.1-pro", "variant": None,
        }
        config = {
            "comparison_id": "test-comparison", "repetitions": 1,
            "panels": [{
                "id": "single", "role": "cost-baseline", "controller": {"name": "test-controller"},
                "intent": "case.intent", "scope": "git diff <BASE> <SNAP>", "packet": "packet-v1",
                "axes_lenses": [{"axis": "correctness", "lens": "skeptic"}], "reviewers": [reviewer],
            }],
        }
        case = corpus.load_case(EVALUATION / "cases" / "clean-money-ceiling")
        report = (
            "AXIS: correctness | LENS: skeptic\nCOVERED: billing diff\n"
            "NOT COVERED: none\nNo findings.\n"
        )
        run_output = (
            json.dumps({"type": "step_start", "sessionID": "ses_live"}) + "\n"
            + json.dumps({"type": "text", "sessionID": "ses_live", "part": {"text": report}}) + "\n"
        ).encode("utf-8")
        session = json.dumps({
            "info": {"id": "ses_live"},
            "messages": [{"type": "assistant", "model": {
                "providerID": "opencode-go", "id": "kimi-k3.1-pro", "variant": None,
            }}],
        }).encode("utf-8")

        def fake_run(argv, **kwargs):
            command = [Path(argv[0]).stem, *argv[1:]]
            if command[:2] == ["opencode", "--version"]:
                return subprocess.CompletedProcess(argv, 0, stdout="opencode vtest\n", stderr="")
            if command[:3] == ["opencode", "session", "export"]:
                return subprocess.CompletedProcess(argv, 0, stdout=session, stderr=b"")
            if command[:2] == ["opencode", "run"]:
                return subprocess.CompletedProcess(argv, 0, stdout=run_output, stderr=b"")
            raise AssertionError(argv)

        with tempfile.TemporaryDirectory(prefix="cr-live-executed-") as temp:
            output = Path(temp) / "baseline"
            summary = live_baseline.run_baseline(
                config, [case], output, execute=True,
                which=lambda name: "C:/tools/opencode.exe", subprocess_run=fake_run,
            )
            planned = summary["runs"][0]
            run_dir = Path(planned["run_dir"])
            document = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
            self.assertTrue((run_dir / "round-1").is_dir())
            self.assertFalse(list(run_dir.rglob("oracle.json")))
            for participant in document["model_identity"]["participants"]:
                for evidence in participant["runtime_evidence"]:
                    self.assertTrue(Path(evidence["path"]).is_file(), evidence["path"])

        self.assertEqual("REVIEWERS COMPLETE", planned["status"])
        self.assertEqual(["correctness"], planned["required_axes"])
        self.assertEqual("NOT RUN", document["evaluation"]["controller_status"])
        self.assertEqual("NOT RUN", document["evaluation"]["scoring_status"])
        self.assertEqual(["correctness"], document["evaluation"]["required_axes"])
        self.assertEqual(
            {"correctness": "COMPLETE"}, document["evaluation"]["axis_status"],
        )
        reviewer_record = document["model_identity"]["participants"][1]
        self.assertEqual("moonshot", reviewer_record["family"])
        self.assertEqual("CROSS-MODEL UNVERIFIED", document["model_identity"]["declaration"])

    def test_malformed_reviewer_output_records_exactly_one_incomplete_report(self):
        reviewer = {
            "name": "baseline", "family": "moonshot", "cli": "opencode",
            "provider": "opencode-go", "model": "kimi-k3.1-pro", "variant": None,
        }
        config = {
            "comparison_id": "test-comparison", "repetitions": 1,
            "panels": [{
                "id": "single", "role": "cost-baseline", "controller": {"name": "test-controller"},
                "intent": "case.intent", "scope": "git diff <BASE> <SNAP>", "packet": "packet-v1",
                "axes_lenses": [{"axis": "correctness", "lens": "skeptic"}], "reviewers": [reviewer],
            }],
        }
        case = corpus.load_case(EVALUATION / "cases" / "money-rounding")
        output_bytes = (json.dumps({
            "type": "text", "sessionID": "ses_malformed",
            "part": {"text": "Understood. I will review it."},
        }) + "\n").encode("utf-8")

        def fake_run(argv, **kwargs):
            command = [Path(argv[0]).stem, *argv[1:]]
            if command[:2] == ["opencode", "--version"]:
                return subprocess.CompletedProcess(argv, 0, stdout="opencode vtest\n", stderr="")
            if command[:2] == ["opencode", "run"]:
                return subprocess.CompletedProcess(argv, 0, stdout=output_bytes, stderr=b"")
            return subprocess.CompletedProcess(argv, 1, stdout=b"", stderr=b"no session")

        with tempfile.TemporaryDirectory(prefix="cr-live-malformed-") as temp:
            output = Path(temp) / "baseline"
            summary = live_baseline.run_baseline(
                config, [case], output, execute=True,
                which=lambda name: "C:/tools/opencode.exe", subprocess_run=fake_run,
            )
            document = json.loads((Path(summary["runs"][0]["run_dir"]) / "run.json").read_text(encoding="utf-8"))

        self.assertEqual("INCOMPLETE", summary["runs"][0]["status"])
        self.assertEqual(1, len(document["reports"]))
        self.assertEqual(1, len(document["observations"]))
        self.assertEqual("malformed", document["reports"][0]["incomplete_reason"])

    def test_nonzero_cli_exit_reports_json_stdout_error_detail(self):
        reviewer = {
            "name": "baseline", "family": "moonshot", "cli": "opencode",
            "provider": "opencode-go", "model": "kimi-k3.1-pro", "variant": None,
        }
        config = {
            "comparison_id": "test-comparison", "repetitions": 1,
            "panels": [{
                "id": "single", "role": "cost-baseline", "controller": {"name": "test-controller"},
                "intent": "case.intent", "scope": "git diff <BASE> <SNAP>", "packet": "packet-v1",
                "axes_lenses": [{"axis": "correctness", "lens": "skeptic"}], "reviewers": [reviewer],
            }],
        }
        case = corpus.load_case(EVALUATION / "cases" / "money-rounding")
        output_bytes = (json.dumps({
            "type": "error", "sessionID": "ses_limit",
            "error": {
                "type": "provider.go-limit", "status": 429,
                "message": "OpenCode Go 5 hour usage limit reached.",
            },
        }) + "\n").encode("utf-8")

        def fake_run(argv, **kwargs):
            command = [Path(argv[0]).stem, *argv[1:]]
            if command[:2] == ["opencode", "--version"]:
                return subprocess.CompletedProcess(argv, 0, stdout="opencode vtest\n", stderr="")
            if command[:2] == ["opencode", "run"]:
                return subprocess.CompletedProcess(argv, 1, stdout=output_bytes, stderr=b"")
            return subprocess.CompletedProcess(argv, 1, stdout=b"", stderr=b"no session")

        with tempfile.TemporaryDirectory(prefix="cr-live-error-") as temp:
            output = Path(temp) / "baseline"
            summary = live_baseline.run_baseline(
                config, [case], output, execute=True,
                which=lambda name: "C:/tools/opencode.exe", subprocess_run=fake_run,
            )
            run_dir = Path(summary["runs"][0]["run_dir"])
            document = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
            raw = (run_dir / "evidence" / "baseline" / "stdout.bin").read_bytes()

        self.assertEqual("INCOMPLETE", summary["runs"][0]["status"])
        self.assertIn("CLI exited 1", summary["runs"][0]["reviewers"][0]["reason"])
        self.assertIn("usage limit", summary["runs"][0]["reviewers"][0]["reason"])
        self.assertIn("usage limit", summary["runs"][0]["reason"])
        self.assertEqual(output_bytes, raw)
        self.assertEqual(1, len(document["reports"]))
        self.assertIn("usage limit", document["reports"][0]["error"])
        self.assertEqual("malformed", document["reports"][0]["incomplete_reason"])

    def test_opencode_captured_output_extracts_only_reviewer_text(self):
        raw = (ROOT / "tests" / "model_identity" / "fixtures" / "opencode-run.jsonl").read_bytes()
        self.assertEqual("OK", live_baseline.extract_report("opencode", raw))

    def test_codex_runtime_evidence_resolves_codex_home_not_hardcoded_dot_codex(self):
        reviewer = {
            "name": "cross-correctness", "family": "deepseek", "cli": "codex",
            "provider": "custom", "model": "deepseek-v4.1-flash", "variant": None,
        }
        config = {
            "comparison_id": "test-comparison", "repetitions": 1,
            "panels": [{
                "id": "cross-model", "role": "primary",
                "controller": {"name": "test-controller"},
                "intent": "case.intent", "scope": "git diff <BASE> <SNAP>",
                "packet": "packet-v1",
                "axes_lenses": [{"axis": "correctness", "lens": "skeptic"}],
                "reviewers": [reviewer],
            }],
        }
        case = corpus.load_case(EVALUATION / "cases" / "money-rounding")
        report = (
            "AXIS: correctness | LENS: skeptic\n"
            "COVERED: billing diff\n"
            "NOT COVERED: none\n"
            "No findings.\n"
        )
        run_output = (
            json.dumps({"type": "thread.started", "thread_id": "codex_probe"}) + "\n"
            + json.dumps({
                "type": "item.completed",
                "item": {"type": "agent_message", "text": report},
            }) + "\n"
        ).encode("utf-8")
        fixture_session = (
            ROOT / "tests" / "model_identity" / "fixtures" / "codex-session.jsonl"
        ).read_bytes()

        def fake_run(argv, **kwargs):
            command = [Path(argv[0]).stem, *argv[1:]]
            if command[:3] == ["codex", "login", "status"]:
                return subprocess.CompletedProcess(argv, 0, stdout="logged in\n", stderr="")
            if command[:2] == ["codex", "--version"]:
                return subprocess.CompletedProcess(argv, 0, stdout="codex-cli test\n", stderr="")
            if command[:2] == ["codex", "exec"]:
                return subprocess.CompletedProcess(argv, 0, stdout=run_output, stderr=b"")
            raise AssertionError(argv)

        with tempfile.TemporaryDirectory(prefix="cr-live-codex-home-") as temp:
            root = Path(temp)
            codex_home = root / "custom-codex-home"
            session_dir = codex_home / "sessions" / "2026" / "12" / "19"
            session_dir.mkdir(parents=True)
            session_path = session_dir / "rollout-2026-12-19T00-00-00-codex_probe.jsonl"
            session_path.write_bytes(fixture_session)
            output = root / "baseline"
            with mock.patch.dict(os.environ, {"CODEX_HOME": str(codex_home)}):
                summary = live_baseline.run_baseline(
                    config, [case], output, execute=True,
                    which=lambda name: "C:/tools/codex.exe", subprocess_run=fake_run,
                )
            planned = summary["runs"][0]
            run_dir = Path(planned["run_dir"])
            document = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))

        self.assertEqual("REVIEWERS COMPLETE", planned["status"])
        participant = document["model_identity"]["participants"][1]
        self.assertEqual(
            {"provider": "custom", "model": "deepseek-v4.1-flash", "variant": None},
            participant["actual"],
        )
        self.assertEqual("deepseek", participant["family"])
        session_evidence = [
            item for item in participant["runtime_evidence"]
            if item["format"] == "codex-session"
        ]
        self.assertEqual(1, len(session_evidence))
        self.assertEqual(str(session_path), session_evidence[0]["path"])
        self.assertEqual("parsed", session_evidence[0]["status"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
