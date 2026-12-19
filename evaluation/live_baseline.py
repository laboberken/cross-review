#!/usr/bin/env python3
"""Run real L2 reviewer baselines or record an explicit NOT RUN matrix."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from corpus import load_cases
from runner import materialize_case


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "cross-review" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import model_identity  # noqa: E402
import run_state  # noqa: E402


REGISTRY = ROOT / "skills" / "cross-review" / "references" / "model-families.json"
FINDING_FORMAT = ROOT / "skills" / "cross-review" / "references" / "finding-format.md"
PACKET = Path(__file__).with_name("packet.md")


def _json_bytes(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _decode(value):
    if value is None:
        return b""
    return value.encode("utf-8") if isinstance(value, str) else value


def extract_report(cli, raw):
    """Extract reviewer Markdown from a real captured L2 format."""
    text = _decode(raw).decode("utf-8")
    if cli == "claude":
        event = json.loads(text)
        if event.get("is_error"):
            raise ValueError(event.get("result", "Claude returned an error"))
        return event["result"].strip()
    reports = []
    for line in text.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if cli == "opencode" and event.get("type") == "text":
            reports.append(event["part"]["text"])
        elif cli == "codex" and event.get("type") == "item.completed":
            item = event.get("item", {})
            if item.get("type") == "agent_message":
                reports.append(item["text"])
    if not reports:
        raise ValueError(f"no reviewer text in {cli} output")
    return "\n".join(reports).strip()


def build_packet(case, base_commit, snapshot, assignment):
    contract = FINDING_FORMAT.read_text(encoding="utf-8")
    contract = contract[contract.index("## Flag a finding only when all of these are true"):]
    return PACKET.read_text(encoding="utf-8").format(
        intent=case["intent"], base_commit=base_commit, snapshot=snapshot,
        axis=assignment["axis"], lens=assignment["lens"],
        finding_contract=contract,
    )


def reviewer_argv(reviewer, packet, executable=None):
    requested = f"{reviewer['provider']}/{reviewer['model']}"
    if reviewer.get("variant"):
        requested += f"#{reviewer['variant']}"
    if reviewer["cli"] == "opencode":
        return [executable or "opencode", "run", "--format", "json", "--model", requested, packet]
    if reviewer["cli"] == "codex":
        return [
            executable or "codex", "exec", "--json", "--sandbox", "read-only",
            "--model", reviewer["model"], packet,
        ]
    if reviewer["cli"] == "claude":
        return [
            executable or "claude", "-p", "--output-format", "json", "--permission-mode", "plan",
            "--allowedTools", "Read Grep Glob Bash", "--model", reviewer["model"], packet,
        ]
    raise ValueError(f"unsupported live CLI: {reviewer['cli']}")


def _authentication_reason(reviewer, subprocess_run, executable=None):
    if reviewer["cli"] == "codex":
        probe = [executable or "codex", "login", "status"]
    elif reviewer["cli"] == "claude":
        probe = [executable or "claude", "auth", "status"]
    else:
        return None
    try:
        result = subprocess_run(probe, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"authentication probe could not run for {reviewer['name']}: {error}"
    if result.returncode:
        detail = (result.stderr or result.stdout or "no probe output").strip()
        return f"authentication probe failed for {reviewer['name']}: {detail}"
    return None


def _version(reviewer, subprocess_run, executable=None):
    result = subprocess_run(
        [executable or reviewer["cli"], "--version"], capture_output=True, text=True, timeout=20,
    )
    return (result.stdout or result.stderr).strip()


def _error_detail(cli, output, limit=400):
    """Extract a one-line failure reason from real CLI output without inventing one."""
    text = _decode(output).decode("utf-8", errors="replace").strip()
    if not text:
        return ""
    if cli in {"opencode", "codex"}:
        for line in text.splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if event.get("type") != "error":
                continue
            error = event.get("error")
            if isinstance(error, dict):
                message = error.get("message") or error.get("name")
            else:
                message = error
            if message:
                return str(message)[:limit]
    return text.splitlines()[0].strip()[:limit]


def _panel_required_axes(panel):
    return list(dict.fromkeys(
        panel.get("required_axes")
        or [item["axis"] for item in panel["axes_lenses"]]
    ))


def _codex_home():
    configured = os.environ.get("CODEX_HOME")
    return Path(configured).expanduser() if configured else Path.home() / ".codex"


def _planned_run(config, panel, case, repetition):
    run_id = f"{config['comparison_id']}-{panel['id']}-{case['id']}-r{repetition}"
    return {
        "comparison_id": config["comparison_id"], "panel_id": panel["id"],
        "case_id": case["id"], "repetition": repetition, "run_id": run_id,
        "required_axes": _panel_required_axes(panel),
        "status": "NOT RUN", "reason": "execution not requested (--execute was not supplied)",
        "run_dir": None, "reviewers": [],
        "scoring": {
            "status": "NOT RUN",
            "reason": "no completed controller rulings and independent oracle scoring",
        },
    }


def _session_evidence(reviewer, raw_path, subprocess_run, evidence_dir, cwd, executable=None):
    session_id = None
    sessions = []
    try:
        if reviewer["cli"] == "opencode":
            sessions = model_identity.opencode_run_sessions(raw_path)
        elif reviewer["cli"] == "codex":
            sessions = model_identity.codex_run_sessions(raw_path)
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        sessions = []
    if len(sessions) == 1:
        session_id = sessions[0]
    evidence = []
    run_format = {"opencode": "opencode-jsonl", "codex": "codex-jsonl"}.get(reviewer["cli"])
    if run_format:
        evidence.append({"format": run_format, "path": str(raw_path)})
    else:
        evidence.append({"format": "claude-json", "path": str(raw_path)})
    if reviewer["cli"] == "opencode" and session_id:
        session_path = evidence_dir / "opencode-session.json"
        try:
            exported = subprocess_run(
                [executable or "opencode", "session", "export", session_id], cwd=cwd,
                capture_output=True, timeout=30,
            )
            session_path.write_bytes(_decode(exported.stdout))
            if exported.returncode == 0 and session_path.stat().st_size:
                evidence.append({"format": "opencode-session", "path": str(session_path)})
        except (OSError, subprocess.TimeoutExpired):
            pass
    elif reviewer["cli"] == "codex" and session_id:
        codex_home = _codex_home()
        matches = sorted((codex_home / "sessions").rglob(f"*{session_id}.jsonl"))
        if len(matches) == 1:
            evidence.append({"format": "codex-session", "path": str(matches[0])})
    return session_id, evidence


def _execute_planned_run(config, panel, case, repetition, output, subprocess_run, timeout, executables):
    planned = _planned_run(config, panel, case, repetition)
    run_dir = output / planned["run_id"]
    if run_dir.exists():
        raise ValueError(f"live output already exists: {run_dir}")
    with tempfile.TemporaryDirectory(prefix="cr-live-scratch-") as temporary:
        scratch = materialize_case(ROOT / "evaluation" / "cases" / case["id"], Path(temporary) / "repo")
        required_axes = _panel_required_axes(panel)
        state = run_state.RunState.initialize(
            scratch.path, scratch.base_commit, scratch.snapshot, run_id=planned["run_id"],
            required_axes=required_axes,
        )
        participants = [{
            "name": panel["controller"].get("name", "controller"), "role": "controller",
            "transport": "controller", "cli": None, "session_id": None,
            "requested": None, "launch_evidence": [], "runtime_evidence": [],
        }]
        reviewer_statuses = []
        for reviewer, assignment in zip(panel["reviewers"], panel["axes_lenses"]):
            evidence_dir = scratch.path / ".git" / "cross-review" / "live-evidence" / reviewer["name"]
            evidence_dir.mkdir(parents=True, exist_ok=True)
            packet = build_packet(
                scratch.case, scratch.base_commit, scratch.snapshot, assignment,
            )
            executable = executables[reviewer["cli"]]
            argv = reviewer_argv(reviewer, packet, executable)
            stdout = b""
            stderr = b""
            returncode = None
            failure = None
            try:
                version = _version(reviewer, subprocess_run, executable)
                completed = subprocess_run(
                    argv, cwd=scratch.path, capture_output=True, timeout=timeout,
                )
                stdout = _decode(completed.stdout)
                stderr = _decode(completed.stderr)
                returncode = completed.returncode
            except subprocess.TimeoutExpired as error:
                stdout = _decode(error.stdout)
                stderr = _decode(error.stderr)
                failure = f"timeout after {timeout}s"
                version = "unavailable after timeout"
            except OSError as error:
                failure = str(error)
                version = "unavailable after launch failure"
            raw_path = evidence_dir / "stdout.bin"
            raw_path.write_bytes(stdout)
            (evidence_dir / "stderr.bin").write_bytes(stderr)
            (evidence_dir / "packet.md").write_text(packet, encoding="utf-8")

            imported = None
            if failure is None and returncode == 0:
                try:
                    report = extract_report(reviewer["cli"], stdout).encode("utf-8")
                    imported = state.import_report(reviewer["name"], 1, report)
                    failure = None if imported["status"] == "complete" else imported.get("error")
                except (ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
                    failure = f"malformed reviewer output: {error}"
            elif failure is None:
                detail = _error_detail(reviewer["cli"], stderr) or _error_detail(reviewer["cli"], stdout)
                failure = (
                    f"CLI exited {returncode}: {detail}" if detail
                    else f"CLI exited {returncode} with no output"
                )
            if failure is not None and imported is None:
                kind = "timeout" if failure.startswith("timeout") else "missing" if not stdout else "malformed"
                imported = state.record_incomplete(
                    reviewer["name"], 1, assignment["axis"], assignment["lens"],
                    kind, failure, raw=stdout or None,
                )
            reviewer_statuses.append({
                "name": reviewer["name"], "axis": assignment["axis"], "lens": assignment["lens"],
                "status": imported["status"], "reason": failure, "returncode": returncode,
                "stdout_sha256": hashlib.sha256(stdout).hexdigest(),
            })
            session_id, runtime_evidence = _session_evidence(
                reviewer, raw_path, subprocess_run, evidence_dir, scratch.path, executable,
            )
            participants.append({
                "name": reviewer["name"], "role": "reviewer", "transport": "L2",
                "cli": {"name": reviewer["cli"], "version": version, "argv": argv},
                "session_id": session_id,
                "requested": {
                    "provider": reviewer["provider"], "model": reviewer["model"],
                    "variant": reviewer.get("variant"),
                },
                "launch_evidence": [{"kind": "explicit-model-argument"}],
                "runtime_evidence": runtime_evidence,
            })

        registry_version, families = model_identity.family_registry(REGISTRY)
        declaration = model_identity.declare(
            {"participants": participants}, registry_version, families,
        )
        shutil.copytree(state.run_dir, run_dir)
        shutil.copytree(
            scratch.path / ".git" / "cross-review" / "live-evidence", run_dir / "evidence",
        )
        final_run_dir = run_dir

    source_evidence = scratch.path / ".git" / "cross-review" / "live-evidence"
    for participant in declaration["participants"]:
        for evidence in participant["runtime_evidence"]:
            evidence_path = Path(evidence["path"])
            if evidence_path.is_relative_to(source_evidence):
                evidence["path"] = str(
                    final_run_dir / "evidence" / evidence_path.relative_to(source_evidence)
                )

    axis_status = {}
    for axis in required_axes:
        statuses = [item["status"] for item in reviewer_statuses if item["axis"] == axis]
        axis_status[axis] = "COMPLETE" if statuses and all(item == "complete" for item in statuses) else "INCOMPLETE"
    run_json = final_run_dir / "run.json"
    document = json.loads(run_json.read_text(encoding="utf-8"))
    document["evaluation"] = {
        "comparison_id": config["comparison_id"], "panel_id": panel["id"],
        "case_id": case["id"], "repetition": repetition,
        "required_axes": required_axes, "axis_status": axis_status,
        "controller_status": "NOT RUN", "scoring_status": "NOT RUN",
        "scoring_reason": "a human/controller must rule observations before the independent scorer reads this run",
    }
    document["model_records"] = declaration["participants"]
    document["model_identity"] = declaration
    run_json.write_bytes(_json_bytes(document))

    planned["run_dir"] = str(final_run_dir)
    planned["reviewers"] = reviewer_statuses
    planned["model_identity"] = {
        "declaration": declaration["declaration"],
        "reviewer_families_line": declaration["reviewer_families_line"],
    }
    complete = all(item["status"] == "complete" for item in reviewer_statuses)
    planned["status"] = "REVIEWERS COMPLETE" if complete else "INCOMPLETE"
    if complete:
        planned["reason"] = "real CLI output retained; controller rulings and oracle scoring NOT RUN"
    else:
        failures = "; ".join(
            f"{item['name']}: {item.get('reason') or item['status']}"
            for item in reviewer_statuses if item["status"] != "complete"
        )
        planned["reason"] = (
            f"real CLI attempt incomplete ({failures}); "
            "controller rulings and oracle scoring NOT RUN"
        )
    return planned


def _markdown(summary):
    lines = [
        "# Live evaluation baseline", "",
        "Only real CLI attempts produce reviewer artifacts. Controller rulings and oracle scores are never synthesized.", "",
        "| Run | Panel | Case | Repetition | Status | Scoring | Reason |",
        "|---|---|---|---:|---|---|---|",
    ]
    for run in summary["runs"]:
        lines.append(
            f"| {run['run_id']} | {run['panel_id']} | {run['case_id']} | {run['repetition']} | "
            f"{run['status']} | {run['scoring']['status']} | {run['reason'].replace('|', '/')} |"
        )
    return "\n".join(lines) + "\n"


def run_baseline(
    config, cases, output, execute=False, panel_ids=None, case_ids=None,
    execute_repetitions=None, which=shutil.which, subprocess_run=subprocess.run,
    timeout=300,
):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    if execute_repetitions is None:
        execute_repetitions = config["repetitions"]
    if not 1 <= execute_repetitions <= config["repetitions"]:
        raise ValueError("execute repetitions must be between one and the configured count")
    runs = []
    for panel in config["panels"]:
        for case in cases:
            for repetition in range(1, config["repetitions"] + 1):
                planned = _planned_run(config, panel, case, repetition)
                selected = (
                    execute and repetition <= execute_repetitions
                    and (panel_ids is None or panel["id"] in panel_ids)
                    and (case_ids is None or case["id"] in case_ids)
                )
                if not selected:
                    if execute:
                        planned["reason"] = (
                            f"not selected for this live smoke (panel/case filters or --repetitions {execute_repetitions})"
                        )
                    runs.append(planned)
                    continue
                executables = {item["cli"]: which(item["cli"]) for item in panel["reviewers"]}
                missing = [cli for cli, executable in executables.items() if executable is None]
                authentication = [
                    reason for reason in (
                        _authentication_reason(item, subprocess_run, executables[item["cli"]])
                        for item in panel["reviewers"] if executables[item["cli"]] is not None
                    ) if reason
                ]
                if missing or authentication:
                    reasons = []
                    if missing:
                        reasons.append(f"CLI not found on PATH: {', '.join(sorted(set(missing)))}")
                    reasons.extend(authentication)
                    planned["reason"] = "; ".join(reasons)
                    runs.append(planned)
                    continue
                runs.append(_execute_planned_run(
                    config, panel, case, repetition, output, subprocess_run, timeout, executables,
                ))
    summary = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "configured_repetitions": config["repetitions"],
        "executed_repetition_limit": execute_repetitions if execute else 0,
        "runs": runs,
    }
    (output / "baseline.json").write_bytes(_json_bytes(summary))
    (output / "baseline.md").write_text(_markdown(summary), encoding="utf-8")
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comparison", type=Path, default=Path(__file__).with_name("comparison.json"))
    parser.add_argument("--cases", type=Path, default=Path(__file__).with_name("cases"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--execute", action="store_true", help="really invoke selected authenticated CLIs")
    parser.add_argument("--panel", action="append", dest="panel_ids")
    parser.add_argument("--case", action="append", dest="case_ids")
    parser.add_argument("--repetitions", type=int, help="selected repetitions to execute; plan retains all configured runs")
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args(argv)
    try:
        from comparison import load_comparison
        config = load_comparison(args.comparison)
        cases = load_cases(args.cases)
        summary = run_baseline(
            config, cases, args.output, execute=args.execute,
            panel_ids=set(args.panel_ids) if args.panel_ids else None,
            case_ids=set(args.case_ids) if args.case_ids else None,
            execute_repetitions=args.repetitions, timeout=args.timeout,
        )
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f"live baseline: {error}", file=sys.stderr)
        return 2
    counts = {}
    for run in summary["runs"]:
        counts[run["status"]] = counts.get(run["status"], 0) + 1
    print(json.dumps(counts, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
