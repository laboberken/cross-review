#!/usr/bin/env python3
"""Independently score a completed T1 run.json against a frozen hidden oracle."""

import argparse
import json
from pathlib import Path
import sys


AXES = {"correctness", "spec", "standards", "undeclared"}


def _matches(observation, finding):
    location = observation.get("location") or {}
    path = location.get("path", "").replace("\\", "/")
    if path not in finding["match"]["paths"]:
        return False
    haystack = f"{observation.get('title', '')}\n{observation.get('evidence', '')}".casefold()
    return any(term.casefold() in haystack for term in finding["match"]["terms_any"])


def _provenance(run):
    return {
        "model_records": run.get("model_records", []),
        "model_identity": run.get("model_identity"),
        "model_identities": run.get("model_identities", []),
    }


def _axis_metrics(oracle, active_findings, observations, accepted, reports, evaluation):
    """Secondary per-axis counts; primary metrics remain underlying findings."""
    axes = {"correctness", "spec", "standards"}
    axes.update(
        observation.get("axis") for observation in observations.values()
        if observation.get("axis")
    )
    axes.update(axis for _, axis in accepted)
    axes.update(report.get("axis") for report in reports if report.get("axis"))
    for expected in oracle["findings"]:
        axes.update(expected.get("required_axes", []))
    axes.update(evaluation.get("required_axes", []))
    not_run = {
        axis for axis in evaluation.get("required_axes", [])
        if evaluation.get("axis_status", {}).get(axis) == "NOT RUN"
    }
    active_ids = {finding["id"] for finding in active_findings}
    metrics = {}
    for axis in sorted(axes):
        matched_oracle_ids = set()
        matched_finding_ids = set()
        for expected in oracle["findings"]:
            for finding in active_findings:
                if (finding["id"], axis) not in accepted:
                    continue
                for observation_id in finding.get("observation_ids", []):
                    observation = observations[observation_id]
                    if observation.get("validity") != "valid" or observation.get("axis") != axis:
                        continue
                    if _matches(observation, expected):
                        matched_oracle_ids.add(expected["id"])
                        matched_finding_ids.add(finding["id"])
                        break
                if expected["id"] in matched_oracle_ids:
                    break
        accepted_on_axis = {
            finding_id for finding_id, ruling_axis in accepted
            if ruling_axis == axis and finding_id in active_ids
        }
        required = {
            expected["id"] for expected in oracle["findings"]
            if axis in expected.get("required_axes", [])
        }
        metrics[axis] = {
            "TP": len(matched_oracle_ids),
            "FP": len(accepted_on_axis - matched_finding_ids),
            "FN": len(required - matched_oracle_ids),
            "incomplete": sum(
                1 for report in reports
                if report.get("status") == "incomplete" and report.get("axis") == axis
            ) + (1 if axis in not_run else 0),
        }
    return metrics


def score_run(run, oracle):
    """Return primary underlying-finding metrics; never infer a clean timeout."""
    if oracle.get("schema_version") != 1 or oracle.get("frozen") is not True:
        raise ValueError("oracle must use schema 1 and be frozen")
    observations = {item["id"]: item for item in run.get("observations", [])}
    accepted = {
        (item["finding_id"], item["axis"])
        for item in run.get("rulings", [])
        if item.get("verdict") == "accepted"
    }
    active_findings = [
        item for item in run.get("findings", []) if item.get("merged_into") is None
    ]
    accepted_finding_ids = {
        item["id"] for item in active_findings
        if any((item["id"], axis) in accepted for axis in AXES)
    }

    oracle_results = []
    true_positive_finding_ids = set()
    for expected in oracle["findings"]:
        matching_ids = []
        for finding in active_findings:
            for observation_id in finding.get("observation_ids", []):
                observation = observations[observation_id]
                if observation.get("validity") != "valid" or not _matches(observation, expected):
                    continue
                if (finding["id"], observation.get("axis")) in accepted:
                    matching_ids.append(finding["id"])
                    break
        matching_ids = sorted(set(matching_ids))
        true_positive_finding_ids.update(matching_ids)
        oracle_results.append({
            "oracle_id": expected["id"],
            "outcome": "TP" if matching_ids else "FN",
            "finding_ids": matching_ids,
            "required_axes": expected.get("required_axes", []),
        })

    false_positive_ids = sorted(accepted_finding_ids - true_positive_finding_ids)
    incomplete_reports = [
        item for item in run.get("reports", []) if item.get("status") == "incomplete"
    ]
    evaluation = run.get("evaluation", {})
    axis_status = evaluation.get("axis_status", {})
    not_run_axes = sorted(
        axis for axis in evaluation.get("required_axes", [])
        if axis_status.get(axis) == "NOT RUN"
    )
    incomplete_units = {("axis", axis) for axis in not_run_axes}
    not_run_set = set(not_run_axes)
    for report in incomplete_reports:
        if report.get("axis") not in not_run_set:
            incomplete_units.add(("report", report.get("id", repr(report))))
    reported_ids = {item.get("id") for item in incomplete_reports}
    for observation in run.get("observations", []):
        if observation.get("validity") == "incomplete" and observation.get("report_id") not in reported_ids:
            incomplete_units.add(("observation", observation["id"]))

    false_negatives = sum(item["outcome"] == "FN" for item in oracle_results)
    result = {
        "schema_version": 1,
        "case_id": oracle["case_id"],
        "run_id": run.get("run_id"),
        "status": "INCOMPLETE" if incomplete_units else "COMPLETE",
        "primary": {
            "TP": len(oracle_results) - false_negatives,
            "FP": len(false_positive_ids),
            "FN": false_negatives,
            "incomplete": len(incomplete_units),
        },
        "axis_metrics": _axis_metrics(
            oracle, active_findings, observations, accepted,
            run.get("reports", []), evaluation,
        ),
        "oracle_results": oracle_results,
        "false_positive_finding_ids": false_positive_ids,
        "incomplete_report_ids": [item.get("id") for item in incomplete_reports],
        "not_run_axes": not_run_axes,
        "evaluation": evaluation,
        "model_provenance": _provenance(run),
    }
    return result


def markdown(result):
    primary = result["primary"]
    lines = [
        "# Cross-review evaluation result",
        "",
        f"Case: {result['case_id']}",
        f"Run: {result['run_id']}",
        f"Status: {result['status']}",
        "",
        "## Primary underlying-finding metrics",
        "",
        f"- TP: {primary['TP']}",
        f"- FP: {primary['FP']}",
        f"- FN: {primary['FN']}",
        f"- Incomplete: {primary['incomplete']}",
        "",
        "## Oracle outcomes",
        "",
    ]
    if result["oracle_results"]:
        for item in result["oracle_results"]:
            lines.append(f"- {item['oracle_id']}: {item['outcome']} ({', '.join(item['finding_ids']) or 'no accepted match'})")
    else:
        lines.append("- No oracle findings (clean/trap case).")
    lines.extend(["", f"False-positive findings: {', '.join(result['false_positive_finding_ids']) or 'none'}"])
    if result["not_run_axes"]:
        lines.append(f"Required axes NOT RUN: {', '.join(result['not_run_axes'])}")
    lines.extend(["", "## Secondary axis metrics", ""])
    if result.get("axis_metrics"):
        lines.append("| Axis | TP | FP | FN | Incomplete |")
        lines.append("|---|---:|---:|---:|---:|")
        for axis, metrics in sorted(result["axis_metrics"].items()):
            lines.append(
                f"| {axis} | {metrics['TP']} | {metrics['FP']} | "
                f"{metrics['FN']} | {metrics['incomplete']} |"
            )
    else:
        lines.append("- No axis metrics.")
    lines.extend(["", "## Model provenance", ""])
    records = result["model_provenance"]["model_records"]
    if records:
        for record in records:
            requested = record.get("requested") or {}
            actual = record.get("actual") or {}
            lines.append(
                f"- {record.get('name', 'participant')}: requested "
                f"{requested.get('provider', 'unknown')}/{requested.get('model', 'unknown')}; actual "
                f"{actual.get('provider', 'unknown')}/{actual.get('model', 'unknown')}"
            )
    else:
        lines.append("- No model records in run.json; identity is UNVERIFIED.")
    identity = result["model_provenance"].get("model_identity")
    if identity:
        lines.extend([
            f"- Panel declaration: {identity.get('declaration', 'CROSS-MODEL UNVERIFIED')}",
            f"- {identity.get('reviewer_families_line', 'REVIEWER FAMILIES: 0')}",
        ])
    return "\n".join(lines) + "\n"


def write_results(result, json_path, markdown_path):
    json_path = Path(json_path)
    markdown_path = Path(markdown_path)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    markdown_path.write_text(markdown(result), encoding="utf-8")
    return json_path, markdown_path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_json", help="completed T1 run.json")
    parser.add_argument("oracle_json", help="frozen oracle, read only by this independent scorer")
    parser.add_argument("--json-output", required=True)
    parser.add_argument("--markdown-output", required=True)
    args = parser.parse_args(argv)
    try:
        run = json.loads(Path(args.run_json).read_text(encoding="utf-8"))
        oracle = json.loads(Path(args.oracle_json).read_text(encoding="utf-8"))
        result = score_run(run, oracle)
        write_results(result, args.json_output, args.markdown_output)
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
        print(f"evaluation scorer: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
