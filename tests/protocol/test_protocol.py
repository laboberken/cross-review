"""Deterministic end-to-end protocol and acceptance-scenario-10 tests.

No model CLIs are invoked. The suite exercises the shipped snapshot script,
run_state.py, model_identity.py, evaluation scorer/report helpers, the
Integration Gate, and a PowerShell-compatible runner.
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
SKILL_DIR = ROOT / "skills" / "cross-review"
SCRIPTS = SKILL_DIR / "scripts"
EVALUATION = ROOT / "evaluation"
FIXTURES = ROOT / "tests" / "model_identity" / "fixtures"


def run(command, cwd, **kwargs):
    return subprocess.run(
        tuple(command), cwd=cwd, check=True, capture_output=True, text=True, **kwargs,
    )


class ProtocolEndToEndTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="cr-protocol-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q", ".")
        self.git("config", "user.email", "protocol@example.invalid")
        self.git("config", "user.name", "protocol-fixture")
        self.write("app.py", "def total():\n    return 1\n\ndef label():\n    return 'v1'\n")
        self.write(
            "check.py",
            'from app import total, label\n\n'
            'assert total() == 2, "total must be 2"\n'
            'assert label() == "v1", "label must stay v1"\n'
            'print("CHECK OK")\n',
        )
        self.git("add", "-A")
        self.git("commit", "-qm", "base")
        # The reviewed change: a defect that the test command catches.
        self.write("app.py", "def total():\n    return 0\n\ndef label():\n    return 'v1'\n")

    def git(self, *arguments):
        return run(("git",) + arguments, self.repo).stdout.strip()

    def write(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def snapshot(self):
        shell = shutil.which("sh") or shutil.which("bash")
        self.assertIsNotNone(shell, "snapshot-baseline.sh requires sh or bash")
        output = run(
            (shell, str(SCRIPTS / "snapshot-baseline.sh")), self.repo,
        ).stdout
        values = {}
        for line in output.splitlines():
            key, separator, value = line.partition("=")
            if separator:
                values[key.strip()] = value.strip()
        self.assertIn("BASE", values)
        self.assertIn("SNAP", values)
        return values["BASE"], values["SNAP"]

    def cli(self, *arguments):
        return run((sys.executable, str(SCRIPTS / "run_state.py"), *arguments), self.root)

    def import_report(self, run_dir, reviewer, round_number, axis, lens, body):
        report_dir = run_dir / f"round-{round_number}"
        report_dir.mkdir(parents=True, exist_ok=True)
        report_path = report_dir / f"{axis}-{lens}.md"
        report_path.write_text(
            f"AXIS: {axis} | LENS: {lens}\n"
            "COVERED: reviewed scope\n"
            "NOT COVERED: none\n"
            + body,
            encoding="utf-8",
        )
        result = json.loads(self.cli(
            "import-report", "--run-dir", str(run_dir), "--reviewer", reviewer,
            "--round", str(round_number), "--report", str(report_path),
        ).stdout)
        return report_path, result

    def test_end_to_end_helpers_cover_identity_findings_evaluation_and_gate(self):
        base, snap = self.snapshot()
        self.assertEqual(base, self.git("rev-parse", "HEAD"))
        self.assertEqual(self.git("diff", "--name-only", base, snap), "app.py")

        run_dir = Path(self.cli(
            "init", "--repo", str(self.repo), "--base", base, "--snapshot", snap,
            "--run-id", "protocol-e2e", "--fix",
        ).stdout.strip())
        self.assertTrue((run_dir / "run.json").is_file())
        test_command = f'"{sys.executable}" -B check.py'
        self.cli(
            "preflight", "--run-dir", str(run_dir), "--test-command", test_command,
        )

        panel = {
            "participants": [
                {
                    "name": "controller",
                    "role": "controller",
                    "transport": "L2",
                    "cli": {
                        "name": "codex",
                        "version": "codex-cli 0.169.0",
                        "argv": ["codex", "exec", "--json", "--model", "deepseek-v4.1-flash"],
                    },
                    "session_id": "codex_probe",
                    "requested": {
                        "provider": "custom",
                        "model": "deepseek-v4.1-flash",
                        "variant": None,
                    },
                    "launch_evidence": [{"kind": "explicit-model-argument", "argv_index": 5}],
                    "runtime_evidence": [{
                        "format": "codex-session",
                        "path": str(FIXTURES / "codex-session.jsonl"),
                    }],
                },
                {
                    "name": "reviewer-correctness",
                    "role": "reviewer",
                    "transport": "L2",
                    "pair": "Skeptic@Correctness",
                    "cli": {
                        "name": "opencode",
                        "version": "v2.6.4",
                        "argv": ["opencode", "run", "--format", "json", "--model",
                                 "opencode-go/kimi-k3.1-pro"],
                    },
                    "session_id": "ses_opencode_probe",
                    "requested": {
                        "provider": "opencode-go",
                        "model": "kimi-k3.1-pro",
                        "variant": None,
                    },
                    "launch_evidence": [{"kind": "explicit-model-argument", "argv_index": 7}],
                    "runtime_evidence": [{
                        "format": "opencode-session",
                        "path": str(FIXTURES / "opencode-session.json"),
                    }],
                },
                {
                    "name": "reviewer-spec",
                    "role": "reviewer",
                    "transport": "L2",
                    "pair": "Skeptic@Spec",
                    "cli": {
                        "name": "opencode",
                        "version": "v2.6.4",
                        "argv": ["opencode", "run", "--format", "json", "--model",
                                 "opencode-go/kimi-k3.1-pro"],
                    },
                    "session_id": "ses_opencode_probe",
                    "requested": {
                        "provider": "opencode-go",
                        "model": "kimi-k3.1-pro",
                        "variant": None,
                    },
                    "launch_evidence": [{"kind": "explicit-model-argument", "argv_index": 7}],
                    "runtime_evidence": [{
                        "format": "opencode-session",
                        "path": str(FIXTURES / "opencode-session.json"),
                    }],
                },
            ],
        }
        panel_path = self.root / "panel.json"
        panel_path.write_text(json.dumps(panel), encoding="utf-8")
        identity_path = self.root / "model-identity.json"
        run((
            sys.executable, str(SCRIPTS / "model_identity.py"), str(panel_path),
            "--output", str(identity_path),
        ), self.root)
        identity = json.loads(identity_path.read_text(encoding="utf-8"))
        self.assertEqual("CROSS-MODEL VERIFIED", identity["declaration"])
        self.assertEqual("REVIEWER FAMILIES: 1", identity["reviewer_families_line"])
        recorded = json.loads(self.cli(
            "record-model-identity", "--run-dir", str(run_dir),
            "--result", str(identity_path),
        ).stdout)
        self.assertEqual(identity, recorded)
        before_retry = (run_dir / "run.json").read_bytes()
        self.cli(
            "record-model-identity", "--run-dir", str(run_dir),
            "--result", str(identity_path),
        )
        self.assertEqual((run_dir / "run.json").read_bytes(), before_retry)

        correctness_path, correctness = self.import_report(
            run_dir, "reviewer-correctness", 1, "correctness", "skeptic",
            "[P1] total returns the wrong value - app.py:2\n"
            "Running check.py fails because total() returns 0 instead of 2.\n",
        )
        spec_path, spec = self.import_report(
            run_dir, "reviewer-spec", 1, "spec", "skeptic",
            "[P1] total violates its required value - app.py:2\n"
            "The spec requires total() == 2; this returns 0.\n",
        )
        _, standards = self.import_report(
            run_dir, "reviewer-standards", 1, "standards", "architect",
            "[P3] Unnecessary indirection - app.py:2\n"
            "A style observation the controller independently rejects.\n",
        )
        self.assertEqual(correctness_path.read_bytes(), (
            run_dir / correctness["raw_path"]
        ).read_bytes())
        retry = json.loads(self.cli(
            "import-report", "--run-dir", str(run_dir), "--reviewer",
            "reviewer-correctness", "--round", "1", "--report", str(correctness_path),
        ).stdout)
        self.assertEqual(correctness, retry)

        finding = json.loads(self.cli(
            "create-finding", "--run-dir", str(run_dir),
            "--observation", *correctness["observation_ids"],
            *spec["observation_ids"], *standards["observation_ids"],
        ).stdout)
        for axis, verdict, reason in (
            ("correctness", "accepted", "check.py fails on the changed tree"),
            ("spec", "accepted", "required value is 1"),
            ("standards", "rejected", "not a standards violation"),
        ):
            self.cli(
                "rule", "--run-dir", str(run_dir), "--finding", finding["id"],
                "--axis", axis, "--verdict", verdict, "--reason", reason,
            )

        review_only_markdown = self.root / "review-only.md"
        self.cli(
            "export", "--run-dir", str(run_dir), "--format", "markdown",
            "--output", str(review_only_markdown),
        )
        pre_fix = review_only_markdown.read_text(encoding="utf-8")
        self.assertIn("Model declaration: CROSS-MODEL VERIFIED", pre_fix)
        self.assertIn("REVIEWER FAMILIES: 1", pre_fix)
        self.assertIn("Integration Gate: NOT RUN", pre_fix)
        self.assertIn("REVIEW COMPLETE", pre_fix)
        self.assertIn("Ruling: ACCEPTED", pre_fix)
        self.assertIn("Ruling: REJECTED", pre_fix)
        self.assertEqual((self.repo / "app.py").read_text(encoding="utf-8"),
                         "def total():\n    return 0\n\ndef label():\n    return 'v1'\n")

        # Independent evaluation scorer reads run JSON only after rulings.
        run_json = self.root / "exported-run.json"
        self.cli(
            "export", "--run-dir", str(run_dir), "--format", "json",
            "--output", str(run_json),
        )
        oracle_path = self.root / "oracle.json"
        oracle_path.write_text(json.dumps({
            "schema_version": 1,
            "case_id": "protocol-e2e",
            "frozen": True,
            "findings": [{
                "id": "e2e-1",
                "required_axes": ["correctness", "spec"],
                "match": {"paths": ["app.py"], "terms_any": ["total"]},
                "expected_fix": "restore total() == 2",
            }],
        }), encoding="utf-8")
        scored_json = self.root / "scored.json"
        scored_md = self.root / "scored.md"
        run((
            sys.executable, str(EVALUATION / "scorer.py"), str(run_json),
            str(oracle_path), "--json-output", str(scored_json),
            "--markdown-output", str(scored_md),
        ), ROOT)
        scored = json.loads(scored_json.read_text(encoding="utf-8"))
        self.assertEqual(
            {"TP": 1, "FP": 0, "FN": 0, "incomplete": 0}, scored["primary"],
        )
        self.assertEqual("COMPLETE", scored["status"])
        self.assertEqual(scored["axis_metrics"]["correctness"]["TP"], 1)
        self.assertEqual(scored["axis_metrics"]["spec"]["TP"], 1)
        self.assertIn("CROSS-MODEL VERIFIED", scored_md.read_text(encoding="utf-8"))

        summary_json = self.root / "summary.json"
        summary_md = self.root / "summary.md"
        run((
            sys.executable, str(EVALUATION / "report.py"), str(scored_json),
            "--json-output", str(summary_json), "--markdown-output", str(summary_md),
        ), ROOT)
        summary = json.loads(summary_json.read_text(encoding="utf-8"))
        self.assertEqual(1, len(summary["runs"]))
        self.assertIn("CROSS-MODEL VERIFIED", summary_md.read_text(encoding="utf-8"))

        authorization = json.loads(self.cli(
            "authorize", "--run-dir", str(run_dir), "--finding", finding["id"],
            "--path", "app.py", "--intent", "restore required total() value",
        ).stdout)
        self.write("app.py", "def total():\n    return 2\n\ndef label():\n    return 'v1'\n")
        _, fixed_snap = self.snapshot()
        resolved = json.loads(self.cli(
            "resolve", "--run-dir", str(run_dir), "--finding", finding["id"],
            "--status", "FIXED", "--evidence",
            "check.py passes against the fixed snapshot",
            "--snapshot", fixed_snap, "--authorization", authorization["id"],
            "--changed-path", "app.py",
        ).stdout)
        self.assertEqual("FIXED", resolved["status"])

        self.import_report(
            run_dir, "reviewer-correctness", 2, "correctness", "skeptic",
            f"## Prior controller-issued Findings\n"
            f"- {finding['id']} [P1] total returns the wrong value — FIXED — "
            "check.py passes.\n"
            "## New findings\nNo findings.\n",
        )
        gate_report_path = run_dir / "gate" / "gate-reviewer.md"
        gate_report_path.parent.mkdir(parents=True, exist_ok=True)
        gate_report_path.write_text(
            "AXIS: correctness | LENS: skeptic\n"
            "COVERED: cumulative base to final snapshot\n"
            "NOT COVERED: none\n"
            "No findings.\n",
            encoding="utf-8",
        )
        gate_report = json.loads(self.cli(
            "import-gate-report", "--run-dir", str(run_dir),
            "--reviewer", "gate-reviewer", "--snapshot", fixed_snap,
            "--freshness", "FRESH", "--report", str(gate_report_path),
        ).stdout)
        self.assertEqual("gate", gate_report["phase"])
        self.assertIsNone(gate_report["round"])
        gate = json.loads(self.cli(
            "gate", "--run-dir", str(run_dir), "--snapshot", fixed_snap,
        ).stdout)
        self.assertEqual("PASS", gate["status"])
        self.assertEqual("passed", gate["test"]["status"])
        self.assertEqual(0, gate["test"]["exit_code"])
        self.assertEqual("FRESH", gate["reviewer"]["freshness"])
        self.assertEqual("Skeptic@Correctness", gate["reviewer"]["pair"])
        self.assertEqual(["app.py"], gate["changed_paths"])
        self.assertEqual(
            {finding["id"]: "FIXED"},
            {item["finding_id"]: item["status"] for item in gate["resolutions"]},
        )

        final_markdown = self.root / "final-report.md"
        self.cli(
            "export", "--run-dir", str(run_dir), "--format", "markdown",
            "--output", str(final_markdown),
        )
        final = final_markdown.read_text(encoding="utf-8")
        self.assertIn("Integration Gate: PASS", final)
        self.assertIn("FRESHNESS: FRESH", final)
        self.assertIn("FIX LOOP COMPLETE — 1 of 1 fixed", final)
        self.assertIn("Resolution: FIXED", final)
        self.assertIn(f"### {finding['id']}", final)
        self.assertNotIn("all fixed", final.lower())
        self.assertEqual((self.repo / "app.py").read_text(encoding="utf-8"),
                         "def total():\n    return 2\n\ndef label():\n    return 'v1'\n")
        self.assertEqual(self.git("status", "--porcelain"), "M app.py")

    def test_existing_snapshot_template_and_fixture_checks_remain_green(self):
        # Snapshot guarantees: no commit, working tree/status unchanged, and a
        # dirty tracked file is visible in the two-object diff.
        status_before = self.git("status", "--porcelain")
        log_before = self.git("log", "--pretty=%H")
        base, snap = self.snapshot()
        self.assertEqual(self.git("status", "--porcelain"), status_before)
        self.assertEqual(self.git("log", "--pretty=%H"), log_before)
        self.assertIn("app.py", self.git("diff", "--name-only", base, snap).split())

        shell = shutil.which("sh") or shutil.which("bash")
        self.assertIsNotNone(shell)
        templates = self.root / "installed-templates"
        templates.mkdir()
        for template in (SKILL_DIR / "templates").glob("*.md"):
            shutil.copyfile(template, templates / template.name)
        check = run(
            (shell, str(SCRIPTS / "check-templates.sh"), templates.as_posix()),
            self.root,
        )
        self.assertIn("template check passed", check.stdout)

        fixture = run((shell, str(ROOT / "tests" / "fixture" / "run-tests.sh"), "fixed"), ROOT)
        self.assertIn("OK", fixture.stderr)
        pwsh = shutil.which("pwsh")
        if pwsh is not None:
            fixture_ps = run(
                (pwsh, "-NoProfile", "-File",
                 str(ROOT / "tests" / "fixture" / "run-tests.ps1"), "fixed"),
                ROOT,
            )
            self.assertIn("OK", fixture_ps.stderr)


class ProtocolDocumentationTests(unittest.TestCase):
    def read(self, relative):
        return (ROOT / relative).read_text(encoding="utf-8")

    def test_skill_and_references_wire_the_integrated_protocol(self):
        skill = self.read("skills/cross-review/SKILL.md")
        packet = self.read("skills/cross-review/references/task-packet.md")
        finding = self.read("skills/cross-review/references/finding-format.md")
        agents = self.read("skills/cross-review/references/agents.md")
        command = self.read("skills/cross-review/commands/cross-review.md")
        for token in (
            "run_state.py init",
            "snapshot-baseline.sh",
            "run_state.py preflight",
            "run_state.py import-report",
            "run_state.py incomplete",
            "run_state.py create-finding",
            "run_state.py record-model-identity",
            "model_identity.py",
            "run_state.py authorize",
            "run_state.py resolve",
            "run_state.py import-gate-report",
            "run_state.py gate",
            "run_state.py export",
            'git diff "$BASE" "$SNAP"',
            'git diff "$SNAP_N" "$SNAP_N+1"',
            "evaluation/scorer.py",
            "first_message.sent: false",
        ):
            self.assertIn(token, skill)
        self.assertNotIn("Deduplicate by location before ruling", skill)
        self.assertNotIn("file the report under", skill)
        self.assertNotIn("all fixed", skill.lower())

        for token in (
            "six ingredients",
            "git diff <BASE> <SNAP>",
            "git diff <PREVIOUS_SNAP> <CURRENT_SNAP>",
            "controller-issued Finding IDs",
            "Integration Gate — cumulative check",
            "AXIS: correctness | LENS: skeptic",
        ):
            self.assertIn(token, packet)
        self.assertNotIn("five ingredients", packet)
        self.assertNotIn("git diff <BASELINE_SHA>", packet)

        for token in ("Observation", "Finding", "Ruling", "Resolution", "incomplete"):
            self.assertIn(token, finding)
        for token in ("model evidence", "opencode-jsonl", "opencode-session",
                      "codex-jsonl", "codex-session"):
            self.assertIn(token, agents)
        self.assertIn("review-only", command)
        self.assertIn("--fix", command)
        self.assertNotIn("--fix-all", command)

    def test_readmes_design_examples_and_ci_are_consistent(self):
        readme = self.read("README.md")
        zh = self.read("README.zh-CN.md")
        design = self.read("docs/design.md")
        workflow = self.read(".github/workflows/validate.yml")
        for text in (readme, zh):
            self.assertIn("npx skills add", text)
            self.assertIn("~/.agents/skills", text)
            self.assertIn("review-only", text)
            self.assertIn("Integration Gate", text)
            self.assertNotIn("~/.claude/skills/cross-review/scripts", text)
        self.assertIn("Edit(.git/cross-review/**)", readme)
        self.assertNotIn("Write(.git/cross-review/**)", readme)
        for heading in (
            "Current state (trusted cross-review, 2026-12-19)",
            "### D28", "### D29", "### D30", "### D31", "### D32", "### D33",
        ):
            self.assertIn(heading, design)
        for example in (
            "skills/cross-review/examples/incremental-rereview.md",
            "skills/cross-review/examples/panel-two-models.md",
            "skills/cross-review/examples/same-model-panel.md",
        ):
            self.assertIn("Historical record", self.read(example))
        self.assertNotIn("Claude Code (Anthropic)", self.read(
            "skills/cross-review/examples/panel-two-models.md"))
        self.assertIn("tests/protocol", workflow)
        self.assertIn("compileall", workflow)

    def test_ci_axis_label_matches_finding_contract_and_glossary_scope(self):
        workflow = self.read(".github/workflows/validate.yml")
        finding = self.read("skills/cross-review/references/finding-format.md")
        glossary = self.read("GLOSSARY.md")

        self.assertIn("axis: undeclared", finding)
        self.assertIn("axis: undeclared", workflow)
        self.assertNotIn("axis-undeclared", workflow)
        self.assertIn("**Evaluation scoring**", glossary)
        self.assertIn("hidden Evaluation Oracle", glossary)
        self.assertIn("not a reviewer verdict", glossary)
        self.assertIn('"score"', glossary)
        self.assertIn("there are rulings", glossary.lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)
