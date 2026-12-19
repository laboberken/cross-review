#!/usr/bin/env python3
"""Aggregate evaluation runs without hiding repetition-level variance."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import statistics
import sys


def summarize(results):
    grouped = defaultdict(list)
    for result in results:
        evaluation = result.get("evaluation", {})
        key = (
            evaluation.get("comparison_id", "unscoped"),
            evaluation.get("panel_id", "unscoped"),
            result["case_id"],
        )
        grouped[key].append(result)

    groups = []
    for (comparison_id, panel_id, case_id), runs in sorted(grouped.items()):
        runs.sort(key=lambda item: (item.get("evaluation", {}).get("repetition", 0), item["run_id"]))
        repetitions = [{
            "run_id": run["run_id"],
            "repetition": run.get("evaluation", {}).get("repetition"),
            "status": run["status"],
            "primary": run["primary"],
        } for run in runs]
        variance = {}
        for metric in ("TP", "FP", "FN", "incomplete"):
            values = [run["primary"][metric] for run in runs]
            variance[metric] = {
                "minimum": min(values),
                "maximum": max(values),
                "mean": statistics.mean(values),
                "population_variance": statistics.pvariance(values),
            }
        groups.append({
            "comparison_id": comparison_id,
            "panel_id": panel_id,
            "case_id": case_id,
            "repetitions": repetitions,
            "variance": variance,
            "model_provenance": runs[0].get("model_provenance", {}),
        })
    return {"schema_version": 1, "runs": results, "groups": groups}


def markdown(summary):
    lines = [
        "# Cross-review evaluation summary",
        "",
        "Every repetition is retained; means never replace per-run results.",
        "",
    ]
    for group in summary["groups"]:
        lines.extend([
            f"## {group['comparison_id']} / {group['panel_id']} / {group['case_id']}",
            "",
            "| Repetition | Run | Status | TP | FP | FN | Incomplete |",
            "|---:|---|---|---:|---:|---:|---:|",
        ])
        for run in group["repetitions"]:
            primary = run["primary"]
            lines.append(
                f"| {run['repetition']} | {run['run_id']} | {run['status']} | "
                f"{primary['TP']} | {primary['FP']} | {primary['FN']} | {primary['incomplete']} |"
            )
        lines.extend(["", "| Metric | Min | Max | Mean | Population variance |", "|---|---:|---:|---:|---:|"])
        for metric, values in group["variance"].items():
            lines.append(
                f"| {metric} | {values['minimum']} | {values['maximum']} | "
                f"{values['mean']:.6f} | {values['population_variance']:.6f} |"
            )
        provenance = group.get("model_provenance") or {}
        identity = provenance.get("model_identity") or {}
        records = provenance.get("model_records") or []
        lines.extend(["", "Model provenance:", ""])
        if identity:
            lines.append(
                f"- Panel declaration: {identity.get('declaration', 'CROSS-MODEL UNVERIFIED')}"
            )
            if identity.get("reviewer_families_line"):
                lines.append(f"- {identity['reviewer_families_line']}")
        if records:
            for record in records:
                requested = record.get("requested") or {}
                actual = record.get("actual") or {}
                lines.append(
                    f"- {record.get('name', 'participant')}: requested "
                    f"{requested.get('provider', 'unknown')}/{requested.get('model', 'unknown')}; actual "
                    f"{actual.get('provider', 'unknown')}/{actual.get('model', 'unknown')}"
                )
        elif not identity:
            lines.append("- No model records; identity is UNVERIFIED.")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def write_summary(results, json_path, markdown_path):
    summary = summarize(results)
    json_path = Path(json_path)
    markdown_path = Path(markdown_path)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    markdown_path.write_text(markdown(summary), encoding="utf-8")
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", nargs="+", help="per-run scorer JSON results")
    parser.add_argument("--json-output", required=True)
    parser.add_argument("--markdown-output", required=True)
    args = parser.parse_args(argv)
    try:
        results = [json.loads(Path(path).read_text(encoding="utf-8")) for path in args.results]
        write_summary(results, args.json_output, args.markdown_output)
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
        print(f"evaluation report: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
