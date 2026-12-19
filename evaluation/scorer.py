#!/usr/bin/env python3
"""Independently score a completed T1 run.json against a frozen hidden oracle."""

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "cross-review" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import provenance  # noqa: E402
from shared import AXES, REVIEW_AXES  # noqa: E402


def _matches(observation, finding):
    location = observation.get("location") or {}
    path = location.get("path", "").replace("\\", "/")
    if path not in finding["match"]["paths"]:
        return False
    haystack = f"{observation.get('title', '')}\n{observation.get('evidence', '')}".casefold()
    return any(term.casefold() in haystack for term in finding["match"]["terms_any"])


def _axis_metrics(
    oracle, active_findings, observations, accepted, reports, evaluation,
    required_axes, covered_axes,
):
    """Secondary per-axis counts; primary metrics remain underlying findings."""
    axes = set(REVIEW_AXES)
    axes.update(
        observation.get("axis") for observation in observations.values()
        if observation.get("axis")
    )
    axes.update(axis for _, axis in accepted)
    axes.update(report.get("axis") for report in reports if report.get("axis"))
    axes.update(required_axes)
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
                    observation = observations.get(observation_id)
                    if (
                        observation is None
                        or observation.get("validity") != "valid"
                        or observation.get("axis") != axis
                    ):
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
        incomplete_count = sum(
            1 for report in reports
            if report.get("axis") == axis and report.get("status") != "complete"
        )
        if axis in required_axes and axis not in covered_axes and not incomplete_count:
            incomplete_count = 1
        metrics[axis] = {
            "TP": len(matched_oracle_ids),
            "FP": len(accepted_on_axis - matched_finding_ids),
            "FN": len(required - matched_oracle_ids),
            "incomplete": incomplete_count,
        }
    return metrics


def score_run(run, oracle):
    """Return primary underlying-finding metrics; never infer a clean timeout."""
    if oracle.get("schema_version") != 1 or oracle.get("frozen") is not True:
        raise ValueError("oracle must use schema 1 and be frozen")
    incomplete_units = {}

    observations = {
        item["id"]: item for item in run.get("observations", [])
        if isinstance(item, dict) and item.get("id")
    }
    accepted = {
        (item["finding_id"], item["axis"])
        for item in run.get("rulings", [])
        if isinstance(item, dict) and item.get("verdict") == "accepted"
    }
    active_findings = [
        item for item in run.get("findings", [])
        if isinstance(item, dict) and item.get("merged_into") is None
    ]
    accepted_finding_ids = {
        item["id"] for item in active_findings
        if any((item["id"], axis) in accepted for axis in AXES)
    }

    evaluation = run.get("evaluation", {})
    if not isinstance(evaluation, dict):
        incomplete_units[("metadata", "evaluation")] = "evaluation metadata is not an object"
        evaluation = {}
    raw_required = evaluation.get("required_axes")
    declared_required = []
    if not isinstance(raw_required, list) or not raw_required:
        incomplete_units[("metadata", "required_axes")] = (
            "required_axes metadata is missing, empty, or not a list"
        )
    else:
        for axis in raw_required:
            if not isinstance(axis, str) or axis not in REVIEW_AXES:
                incomplete_units[("metadata", f"required_axis:{axis!r}")] = (
                    f"invalid required axis: {axis!r}"
                )
            elif axis not in declared_required:
                declared_required.append(axis)
        if not declared_required:
            incomplete_units[("metadata", "required_axes")] = (
                "required_axes metadata has no valid review axes"
            )
    oracle_required = []
    for expected in oracle["findings"]:
        expected_axes = expected.get("required_axes", [])
        if not isinstance(expected_axes, list):
            incomplete_units[("metadata", f"oracle_required_axes:{expected.get('id')}")] = (
                f"oracle finding {expected.get('id')} has invalid required_axes"
            )
            continue
        for axis in expected_axes:
            if not isinstance(axis, str) or axis not in REVIEW_AXES:
                incomplete_units[("metadata", f"oracle_required_axis:{axis!r}")] = (
                    f"oracle finding {expected.get('id')} requires invalid axis {axis!r}"
                )
            elif axis not in oracle_required:
                oracle_required.append(axis)
    required_axes = declared_required + [
        axis for axis in oracle_required if axis not in declared_required
    ]

    raw_reports = run.get("reports", [])
    if not isinstance(raw_reports, list):
        incomplete_units[("metadata", "reports")] = "reports must be a list"
        raw_reports = []
    reports = [item for item in raw_reports if isinstance(item, dict)]
    if len(reports) != len(raw_reports):
        incomplete_units[("metadata", "reports")] = "reports contain non-object entries"
    incomplete_report_ids = []
    complete_axes = set()
    for index, report in enumerate(reports):
        report_id = report.get("id")
        if not isinstance(report_id, str) or not report_id:
            report_id = f"report-index-{index}"
        axis = report.get("axis")
        status = report.get("status")
        if status == "complete":
            if axis in REVIEW_AXES:
                complete_axes.add(axis)
        else:
            incomplete_report_ids.append(report_id)
            incomplete_units[("report", report_id)] = (
                f"report {report_id} on {axis or 'undeclared'} axis is not complete "
                f"(status {status!r})"
            )

    axis_status = evaluation.get("axis_status", {})
    if not isinstance(axis_status, dict):
        incomplete_units[("metadata", "axis_status")] = "axis_status must be an object"
        axis_status = {}
    not_run_axes = []
    covered_axes = set()
    for axis in required_axes:
        status = axis_status.get(axis)
        covered = axis in complete_axes
        if status == "NOT RUN":
            not_run_axes.append(axis)
            incomplete_units[("axis", axis)] = f"required axis {axis} is NOT RUN"
        elif status not in (None, "COMPLETE", "INCOMPLETE"):
            incomplete_units[("axis", axis)] = (
                f"required axis {axis} has invalid status {status!r}"
            )
        elif status == "INCOMPLETE":
            incomplete_units[("axis", axis)] = f"required axis {axis} is INCOMPLETE"
        elif not covered:
            has_incomplete_report = any(
                report.get("axis") == axis and report.get("status") != "complete"
                for report in reports
            )
            if not has_incomplete_report:
                incomplete_units[("axis", axis)] = (
                    f"required axis {axis} has no complete covering report"
                )
        if (
            covered
            and status in (None, "COMPLETE")
        ):
            covered_axes.add(axis)
    not_run_axes.sort()

    oracle_results = []
    true_positive_finding_ids = set()
    for expected in oracle["findings"]:
        expected_axes = expected.get("required_axes", [])
        coverage_ok = isinstance(expected_axes, list) and all(
            axis in covered_axes for axis in expected_axes
        )
        raw_matching_ids = []
        for finding in active_findings:
            for observation_id in finding.get("observation_ids", []):
                observation = observations.get(observation_id)
                if (
                    observation is None
                    or observation.get("validity") != "valid"
                    or not _matches(observation, expected)
                ):
                    continue
                if (finding["id"], observation.get("axis")) in accepted:
                    raw_matching_ids.append(finding["id"])
                    break
        raw_matching_ids = sorted(set(raw_matching_ids))
        true_positive_finding_ids.update(raw_matching_ids)
        matching_ids = raw_matching_ids if coverage_ok else []
        oracle_results.append({
            "oracle_id": expected["id"],
            "outcome": "TP" if matching_ids else "FN",
            "finding_ids": matching_ids,
            "required_axes": expected.get("required_axes", []),
        })

    false_positive_ids = sorted(accepted_finding_ids - true_positive_finding_ids)
    incomplete_report_set = set(incomplete_report_ids)
    for observation in observations.values():
        if (
            observation.get("validity") != "valid"
            and observation.get("report_id") not in incomplete_report_set
        ):
            incomplete_units[("observation", observation["id"])] = (
                f"observation {observation['id']} is invalid or incomplete"
            )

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
            reports, evaluation, required_axes, covered_axes,
        ),
        "oracle_results": oracle_results,
        "false_positive_finding_ids": false_positive_ids,
        "incomplete_report_ids": incomplete_report_ids,
        "incomplete_reasons": sorted(incomplete_units.values()),
        "not_run_axes": not_run_axes,
        "evaluation": evaluation,
        "model_provenance": provenance.collect_provenance(run),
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
    for reason in result.get("incomplete_reasons") or []:
        lines.append(f"- Incomplete reason: {reason}")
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
    lines.extend(provenance.markdown_lines(result["model_provenance"]))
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
