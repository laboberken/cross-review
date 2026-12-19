"""Collect and render real run model provenance consistently for evaluation."""


def collect_provenance(run):
    """Return only provenance fields actually produced in run.json."""
    return {
        "model_records": run.get("model_records", []),
        "model_identity": run.get("model_identity"),
    }


def markdown_lines(provenance):
    lines = []
    records = provenance.get("model_records") or []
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
        lines.append("- No model records; identity is UNVERIFIED.")
    identity = provenance.get("model_identity")
    if identity:
        lines.append(
            f"- Panel declaration: {identity.get('declaration', 'CROSS-MODEL UNVERIFIED')}"
        )
        if identity.get("reviewer_families_line"):
            lines.append(f"- {identity['reviewer_families_line']}")
    return lines
