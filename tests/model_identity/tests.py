import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / "skills" / "cross-review" / "scripts" / "model_identity.py"


class ModelIdentityCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.registry = self.directory / "registry.json"
        self.registry.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "registry_version": "test-v1",
                    "models": [
                        {
                            "provider": "provider-a",
                            "model": "model-a",
                            "family": "family-a",
                        },
                        {
                            "provider": "provider-b",
                            "model": "model-b",
                            "family": "family-b",
                        },
                        {
                            "provider": "opencode-go",
                            "model": "kimi-k3.1-pro",
                            "family": "moonshot",
                        },
                        {
                            "provider": "custom",
                            "model": "deepseek-v4.1-flash",
                            "family": "deepseek",
                        },
                    ],
                }
            ),
            encoding="utf-8",
        )

    def tearDown(self):
        self.temp.cleanup()

    def run_cli(self, panel):
        panel_path = self.directory / "panel.json"
        panel_path.write_text(json.dumps(panel), encoding="utf-8")
        result = subprocess.run(
            [
                sys.executable,
                str(CLI),
                str(panel_path),
                "--registry",
                str(self.registry),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        return json.loads(result.stdout)

    @staticmethod
    def participant(name, role, provider, model):
        return {
            "name": name,
            "role": role,
            "transport": "L2",
            "cli": {
                "name": "opencode",
                "version": "v2.6.4",
                "argv": [
                    "opencode",
                    "run",
                    "--format",
                    "json",
                    "--model",
                    f"{provider}/{model}",
                ],
            },
            "session_id": "ses_requested_only",
            "requested": {
                "provider": provider,
                "model": model,
                "variant": None,
            },
            "launch_evidence": [
                {"kind": "explicit-model-argument", "argv_index": 5}
            ],
            "runtime_evidence": [],
        }

    def test_explicit_model_arguments_without_runtime_evidence_are_unverified(self):
        result = self.run_cli(
            {
                "participants": [
                    self.participant(
                        "controller", "controller", "provider-a", "model-a"
                    ),
                    self.participant(
                        "reviewer-1", "reviewer", "provider-b", "model-b"
                    ),
                ]
            }
        )

        self.assertEqual("CROSS-MODEL UNVERIFIED", result["declaration"])
        self.assertEqual("REVIEWER FAMILIES: 0", result["reviewer_families_line"])
        self.assertEqual("test-v1", result["registry_version"])
        for participant in result["participants"]:
            self.assertIsNone(participant["actual"])
            self.assertIsNone(participant["family"])
            self.assertEqual("ses_requested_only", participant["session_id"])
            self.assertEqual(
                "explicit-model-argument",
                participant["launch_evidence"][0]["kind"],
            )
            self.assertEqual(
                "provider-b/model-b"
                if participant["role"] == "reviewer"
                else "provider-a/model-a",
                participant["cli"]["argv"][5],
            )

    def test_opencode_session_export_records_actual_identity_and_conflict(self):
        controller = self.participant(
            "controller", "controller", "provider-a", "model-a"
        )
        reviewer = self.participant(
            "reviewer-1", "reviewer", "provider-a", "model-a"
        )
        reviewer["session_id"] = "ses_opencode_probe"
        reviewer["runtime_evidence"] = [
            {
                "format": "opencode-session",
                "path": str(
                    ROOT
                    / "tests"
                    / "model_identity"
                    / "fixtures"
                    / "opencode-session.json"
                ),
            }
        ]

        result = self.run_cli({"participants": [controller, reviewer]})
        record = result["participants"][1]

        self.assertEqual("CROSS-MODEL UNVERIFIED", result["declaration"])
        self.assertEqual("REVIEWER FAMILIES: 1", result["reviewer_families_line"])
        self.assertEqual(
            {
                "provider": "opencode-go",
                "model": "kimi-k3.1-pro",
                "variant": "default",
            },
            record["actual"],
        )
        self.assertEqual("moonshot", record["family"])
        self.assertEqual("parsed", record["runtime_evidence"][0]["status"])
        self.assertEqual(
            [
                {
                    "kind": "requested-vs-actual",
                    "requested": {
                        "provider": "provider-a",
                        "model": "model-a",
                        "variant": None,
                    },
                    "actual": {
                        "provider": "opencode-go",
                        "model": "kimi-k3.1-pro",
                        "variant": "default",
                    },
                }
            ],
            record["conflicts"],
        )

    def test_captured_runtime_evidence_supports_cross_model_verified(self):
        controller = self.participant(
            "controller", "controller", "custom", "deepseek-v4.1-flash"
        )
        controller["requested"]["variant"] = "high"
        controller["cli"] = {
            "name": "codex",
            "version": "codex-cli 0.169.0",
            "argv": [
                "codex",
                "exec",
                "--json",
                "--model",
                "deepseek-v4.1-flash",
            ],
        }
        controller["session_id"] = "codex_probe"
        controller["runtime_evidence"] = [
            {
                "format": "codex-session",
                "path": str(
                    ROOT
                    / "tests"
                    / "model_identity"
                    / "fixtures"
                    / "codex-session.jsonl"
                ),
            }
        ]
        reviewer = self.participant(
            "reviewer-1", "reviewer", "opencode-go", "kimi-k3.1-pro"
        )
        reviewer["session_id"] = "ses_opencode_probe"
        reviewer["runtime_evidence"] = [
            {
                "format": "opencode-session",
                "path": str(
                    ROOT
                    / "tests"
                    / "model_identity"
                    / "fixtures"
                    / "opencode-session.json"
                ),
            }
        ]

        result = self.run_cli({"participants": [controller, reviewer]})

        self.assertEqual("CROSS-MODEL VERIFIED", result["declaration"])
        self.assertEqual("REVIEWER FAMILIES: 1", result["reviewer_families_line"])
        self.assertEqual(["moonshot"], result["reviewer_families"])
        self.assertEqual(
            {
                "provider": "custom",
                "model": "deepseek-v4.1-flash",
                "variant": None,
            },
            result["participants"][0]["actual"],
        )
        self.assertEqual("deepseek", result["participants"][0]["family"])
        self.assertEqual([], result["participants"][0]["conflicts"])
        self.assertEqual(
            "codex-cli 0.169.0", result["participants"][0]["cli"]["version"]
        )

    def test_shared_actual_family_is_same_family_and_counts_reviewers_separately(self):
        opencode_evidence = {
            "format": "opencode-session",
            "path": str(
                ROOT
                / "tests"
                / "model_identity"
                / "fixtures"
                / "opencode-session.json"
            ),
        }
        controller = self.participant(
            "controller", "controller", "opencode-go", "kimi-k3.1-pro"
        )
        controller["session_id"] = "ses_opencode_probe"
        controller["runtime_evidence"] = [opencode_evidence]

        reviewer_deepseek = self.participant(
            "reviewer-1", "reviewer", "custom", "deepseek-v4.1-flash"
        )
        reviewer_deepseek["session_id"] = "codex_probe"
        reviewer_deepseek["runtime_evidence"] = [
            {
                "format": "codex-session",
                "path": str(
                    ROOT
                    / "tests"
                    / "model_identity"
                    / "fixtures"
                    / "codex-session.jsonl"
                ),
            }
        ]

        reviewer_moonshot = self.participant(
            "reviewer-2", "reviewer", "opencode-go", "kimi-k3.1-pro"
        )
        reviewer_moonshot["session_id"] = "ses_opencode_probe"
        reviewer_moonshot["runtime_evidence"] = [opencode_evidence]

        result = self.run_cli(
            {
                "participants": [
                    controller,
                    reviewer_deepseek,
                    reviewer_moonshot,
                ]
            }
        )

        self.assertEqual("SAME-FAMILY", result["declaration"])
        self.assertEqual("REVIEWER FAMILIES: 2", result["reviewer_families_line"])
        self.assertEqual(
            ["deepseek", "moonshot"], result["reviewer_families"]
        )

    def test_opencode_run_output_binds_the_exported_session(self):
        controller = self.participant(
            "controller", "controller", "custom", "deepseek-v4.1-flash"
        )
        controller["session_id"] = "codex_probe"
        controller["runtime_evidence"] = [
            {
                "format": "codex-session",
                "path": str(
                    ROOT
                    / "tests"
                    / "model_identity"
                    / "fixtures"
                    / "codex-session.jsonl"
                ),
            }
        ]
        reviewer = self.participant(
            "reviewer-1", "reviewer", "opencode-go", "kimi-k3.1-pro"
        )
        reviewer["session_id"] = None
        reviewer["runtime_evidence"] = [
            {
                "format": "opencode-jsonl",
                "path": str(
                    ROOT
                    / "tests"
                    / "model_identity"
                    / "fixtures"
                    / "opencode-run.jsonl"
                ),
            },
            {
                "format": "opencode-session",
                "path": str(
                    ROOT
                    / "tests"
                    / "model_identity"
                    / "fixtures"
                    / "opencode-session.json"
                ),
            },
        ]

        result = self.run_cli({"participants": [controller, reviewer]})
        reviewer_record = result["participants"][1]

        self.assertEqual("CROSS-MODEL VERIFIED", result["declaration"])
        self.assertEqual("ses_opencode_probe", reviewer_record["session_id"])
        self.assertEqual(
            "parsed", reviewer_record["runtime_evidence"][0]["status"]
        )
        self.assertEqual(
            [], reviewer_record["runtime_evidence"][0]["identities"]
        )
        self.assertEqual("moonshot", reviewer_record["family"])

    def test_codex_run_output_binds_the_session_without_proving_a_model(self):
        controller = self.participant(
            "controller", "controller", "opencode-go", "kimi-k3.1-pro"
        )
        controller["session_id"] = "ses_opencode_probe"
        controller["runtime_evidence"] = [
            {
                "format": "opencode-session",
                "path": str(
                    ROOT
                    / "tests"
                    / "model_identity"
                    / "fixtures"
                    / "opencode-session.json"
                ),
            }
        ]
        reviewer = self.participant(
            "reviewer-1", "reviewer", "custom", "deepseek-v4.1-flash"
        )
        reviewer["session_id"] = None
        reviewer["runtime_evidence"] = [
            {
                "format": "codex-jsonl",
                "path": str(
                    ROOT
                    / "tests"
                    / "model_identity"
                    / "fixtures"
                    / "codex-run.jsonl"
                ),
            },
            {
                "format": "codex-session",
                "path": str(
                    ROOT
                    / "tests"
                    / "model_identity"
                    / "fixtures"
                    / "codex-session.jsonl"
                ),
            },
        ]

        result = self.run_cli({"participants": [controller, reviewer]})
        reviewer_record = result["participants"][1]

        self.assertEqual("CROSS-MODEL VERIFIED", result["declaration"])
        self.assertEqual("codex_probe", reviewer_record["session_id"])
        self.assertEqual(
            "parsed", reviewer_record["runtime_evidence"][0]["status"]
        )
        self.assertEqual(
            [], reviewer_record["runtime_evidence"][0]["identities"]
        )
        self.assertEqual("deepseek", reviewer_record["family"])

    def test_conflicting_session_evidence_is_preserved_and_unverified(self):
        controller = self.participant(
            "controller", "controller", "opencode-go", "kimi-k3.1-pro"
        )
        controller["session_id"] = "ses_opencode_probe"
        controller["runtime_evidence"] = [
            {
                "format": "opencode-session",
                "path": str(
                    ROOT
                    / "tests"
                    / "model_identity"
                    / "fixtures"
                    / "opencode-session.json"
                ),
            }
        ]
        reviewer = self.participant(
            "reviewer-1", "reviewer", "custom", "deepseek-v4.1-flash"
        )
        reviewer["session_id"] = "launch_session"
        reviewer["runtime_evidence"] = [
            {
                "format": "codex-jsonl",
                "path": str(
                    ROOT
                    / "tests"
                    / "model_identity"
                    / "fixtures"
                    / "codex-run.jsonl"
                ),
            },
            {
                "format": "codex-session",
                "path": str(
                    ROOT
                    / "tests"
                    / "model_identity"
                    / "fixtures"
                    / "codex-session.jsonl"
                ),
            },
        ]

        result = self.run_cli({"participants": [controller, reviewer]})
        record = result["participants"][1]

        self.assertEqual("CROSS-MODEL UNVERIFIED", result["declaration"])
        self.assertIsNone(record["actual"])
        self.assertIsNone(record["family"])
        self.assertEqual("session-mismatch", record["runtime_evidence"][1]["status"])
        self.assertEqual(
            {
                "kind": "session-id",
                "launch": "launch_session",
                "runtime": ["codex_probe"],
            },
            record["conflicts"][0],
        )

    def test_conflicting_runtime_identities_are_preserved_and_unverified(self):
        fixture = ROOT / "tests" / "model_identity" / "fixtures"
        conflicted_document = json.loads(
            (fixture / "opencode-session.json").read_text(encoding="utf-8")
        )
        conflicted_document["messages"].append(
            {
                "id": "msg_conflicting_assistant",
                "type": "assistant",
                "model": {
                    "providerID": "custom",
                    "id": "deepseek-v4.1-flash",
                    "variant": None,
                },
            }
        )
        conflicted_path = self.directory / "conflicted-opencode-session.json"
        conflicted_path.write_text(
            json.dumps(conflicted_document), encoding="utf-8"
        )

        controller = self.participant(
            "controller", "controller", "custom", "deepseek-v4.1-flash"
        )
        controller["session_id"] = "codex_probe"
        controller["runtime_evidence"] = [
            {
                "format": "codex-session",
                "path": str(fixture / "codex-session.jsonl"),
            }
        ]
        reviewer = self.participant(
            "reviewer-1", "reviewer", "opencode-go", "kimi-k3.1-pro"
        )
        reviewer["session_id"] = "ses_opencode_probe"
        reviewer["runtime_evidence"] = [
            {"format": "opencode-session", "path": str(conflicted_path)}
        ]

        result = self.run_cli({"participants": [controller, reviewer]})
        record = result["participants"][1]

        self.assertEqual("CROSS-MODEL UNVERIFIED", result["declaration"])
        self.assertIsNone(record["actual"])
        self.assertIsNone(record["family"])
        self.assertEqual(2, len(record["runtime_evidence"][0]["identities"]))
        self.assertEqual(
            {
                "kind": "runtime-identities",
                "identities": record["runtime_evidence"][0]["identities"],
            },
            record["conflicts"][0],
        )

    def test_shipped_registry_supports_byte_repeatable_cli_output(self):
        fixture = ROOT / "tests" / "model_identity" / "fixtures"
        controller = self.participant(
            "controller", "controller", "custom", "deepseek-v4.1-flash"
        )
        controller["session_id"] = "codex_probe"
        controller["runtime_evidence"] = [
            {
                "format": "codex-session",
                "path": str(fixture / "codex-session.jsonl"),
            }
        ]
        reviewer = self.participant(
            "reviewer-1", "reviewer", "opencode-go", "kimi-k3.1-pro"
        )
        reviewer["session_id"] = "ses_opencode_probe"
        reviewer["runtime_evidence"] = [
            {
                "format": "opencode-session",
                "path": str(fixture / "opencode-session.json"),
            }
        ]
        panel_path = self.directory / "shipped-registry-panel.json"
        panel_path.write_text(
            json.dumps({"participants": [controller, reviewer]}), encoding="utf-8"
        )
        command = [sys.executable, str(CLI), str(panel_path)]

        first = subprocess.run(command, check=True, capture_output=True)
        second = subprocess.run(command, check=True, capture_output=True)
        result = json.loads(first.stdout)

        self.assertEqual(first.stdout, second.stdout)
        self.assertEqual("2026-12-19.1", result["registry_version"])
        self.assertEqual("CROSS-MODEL VERIFIED", result["declaration"])
        self.assertEqual("REVIEWER FAMILIES: 1", result["reviewer_families_line"])

    def test_run_output_without_an_exported_model_remains_unverified(self):
        fixture = ROOT / "tests" / "model_identity" / "fixtures"
        controller = self.participant(
            "controller", "controller", "custom", "deepseek-v4.1-flash"
        )
        controller["session_id"] = "codex_probe"
        controller["runtime_evidence"] = [
            {
                "format": "codex-session",
                "path": str(fixture / "codex-session.jsonl"),
            }
        ]
        reviewer = self.participant(
            "reviewer-1", "reviewer", "opencode-go", "kimi-k3.1-pro"
        )
        reviewer["session_id"] = None
        reviewer["runtime_evidence"] = [
            {
                "format": "opencode-jsonl",
                "path": str(fixture / "opencode-run.jsonl"),
            }
        ]

        result = self.run_cli({"participants": [controller, reviewer]})
        record = result["participants"][1]

        self.assertEqual("CROSS-MODEL UNVERIFIED", result["declaration"])
        self.assertEqual("ses_opencode_probe", record["session_id"])
        self.assertIsNone(record["actual"])
        self.assertIsNone(record["family"])

    def test_registry_does_not_infer_a_family_from_a_model_prefix(self):
        fixture = ROOT / "tests" / "model_identity" / "fixtures"
        unknown_document = json.loads(
            (fixture / "codex-session.jsonl").read_text(encoding="utf-8")
            .splitlines()[0]
        )
        unknown_path = self.directory / "unknown-codex-session.jsonl"
        with unknown_path.open("w", encoding="utf-8") as stream:
            stream.write(json.dumps(unknown_document) + "\n")
            stream.write(
                json.dumps(
                    {
                        "type": "turn_context",
                        "payload": {"model": "deepseek-v4.1-flash-unregistered"},
                    }
                )
                + "\n"
            )

        controller = self.participant(
            "controller", "controller", "opencode-go", "kimi-k3.1-pro"
        )
        controller["session_id"] = "ses_opencode_probe"
        controller["runtime_evidence"] = [
            {
                "format": "opencode-session",
                "path": str(fixture / "opencode-session.json"),
            }
        ]
        reviewer = self.participant(
            "reviewer-1", "reviewer", "custom", "deepseek-v4.1-flash"
        )
        reviewer["session_id"] = "codex_probe"
        reviewer["runtime_evidence"] = [
            {"format": "codex-session", "path": str(unknown_path)}
        ]

        result = self.run_cli({"participants": [controller, reviewer]})
        record = result["participants"][1]

        self.assertEqual("CROSS-MODEL UNVERIFIED", result["declaration"])
        self.assertEqual("deepseek-v4.1-flash-unregistered", record["actual"]["model"])
        self.assertIsNone(record["family"])
        self.assertEqual("REVIEWER FAMILIES: 0", result["reviewer_families_line"])

    def test_unsupported_l3_evidence_remains_unverified(self):
        fixture = ROOT / "tests" / "model_identity" / "fixtures"
        screen = self.directory / "l3-screen.txt"
        screen.write_text(
            "provider=custom model=deepseek-v4.1-flash", encoding="utf-8"
        )
        controller = self.participant(
            "controller", "controller", "opencode-go", "kimi-k3.1-pro"
        )
        controller["session_id"] = "ses_opencode_probe"
        controller["runtime_evidence"] = [
            {
                "format": "opencode-session",
                "path": str(fixture / "opencode-session.json"),
            }
        ]
        reviewer = self.participant(
            "reviewer-1", "reviewer", "custom", "deepseek-v4.1-flash"
        )
        reviewer["transport"] = "L3"
        reviewer["runtime_evidence"] = [
            {"format": "l3-screen", "path": str(screen)}
        ]

        result = self.run_cli({"participants": [controller, reviewer]})
        record = result["participants"][1]

        self.assertEqual("CROSS-MODEL UNVERIFIED", result["declaration"])
        self.assertEqual("unsupported-format", record["runtime_evidence"][0]["status"])
        self.assertIsNone(record["actual"])

    def test_malformed_runtime_evidence_is_unverified_not_a_cli_failure(self):
        fixture = ROOT / "tests" / "model_identity" / "fixtures"
        malformed = self.directory / "malformed-opencode-session.json"
        malformed.write_text("{not-json", encoding="utf-8")
        controller = self.participant(
            "controller", "controller", "custom", "deepseek-v4.1-flash"
        )
        controller["session_id"] = "codex_probe"
        controller["runtime_evidence"] = [
            {
                "format": "codex-session",
                "path": str(fixture / "codex-session.jsonl"),
            }
        ]
        reviewer = self.participant(
            "reviewer-1", "reviewer", "opencode-go", "kimi-k3.1-pro"
        )
        reviewer["session_id"] = "ses_opencode_probe"
        reviewer["runtime_evidence"] = [
            {"format": "opencode-session", "path": str(malformed)}
        ]

        result = self.run_cli({"participants": [controller, reviewer]})
        record = result["participants"][1]

        self.assertEqual("CROSS-MODEL UNVERIFIED", result["declaration"])
        self.assertEqual("invalid-evidence", record["runtime_evidence"][0]["status"])
        self.assertEqual([], record["runtime_evidence"][0]["identities"])
        self.assertIsNone(record["actual"])

    def test_output_option_repeats_utf8_json_without_corrupting_state(self):
        panel_path = self.directory / "output-panel.json"
        panel_path.write_text(
            json.dumps(
                {
                    "participants": [
                        self.participant(
                            "controller", "controller", "provider-a", "model-a"
                        ),
                        self.participant(
                            "reviewer-1", "reviewer", "provider-b", "model-b"
                        ),
                    ]
                }
            ),
            encoding="utf-8",
        )
        output_path = self.directory / "model-identity-result.json"
        command = [
            sys.executable,
            str(CLI),
            str(panel_path),
            "--registry",
            str(self.registry),
            "--output",
            str(output_path),
        ]

        first = subprocess.run(command, check=True, capture_output=True)
        first_bytes = output_path.read_bytes()
        second = subprocess.run(command, check=True, capture_output=True)
        second_bytes = output_path.read_bytes()

        self.assertEqual(b"", first.stdout)
        self.assertEqual(b"", second.stdout)
        self.assertEqual(first_bytes, second_bytes)
        self.assertFalse(second_bytes.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(
            "CROSS-MODEL UNVERIFIED", json.loads(second_bytes)["declaration"]
        )


if __name__ == "__main__":
    unittest.main()
