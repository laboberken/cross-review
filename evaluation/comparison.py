"""Load and enforce the equal-panel primary comparison configuration."""

import copy
import json
from pathlib import Path


FIXED_FIELDS = ("controller", "intent", "scope", "packet", "axes_lenses")


def load_comparison(path):
    with Path(path).open(encoding="utf-8") as stream:
        source = json.load(stream)
    if source.get("schema_version") != 1:
        raise ValueError("unsupported comparison schema_version")
    if source.get("repetitions", 0) < 3:
        raise ValueError("a primary comparison needs at least three repetitions")
    fixed = source["fixed"]
    for field in FIXED_FIELDS:
        if field not in fixed:
            raise ValueError(f"comparison fixed field is missing: {field}")

    panels = []
    for source_panel in source["panels"]:
        panel = copy.deepcopy(source_panel)
        for field in FIXED_FIELDS:
            if field == "axes_lenses" and panel["role"] == "cost-baseline":
                panel[field] = copy.deepcopy(source_panel.get(field, fixed[field][:1]))
            else:
                panel[field] = copy.deepcopy(fixed[field])
        if panel["role"] == "cost-baseline" and len(panel["reviewers"]) != 1:
            raise ValueError("a single-reviewer cost baseline must have one reviewer")
        if len(panel["axes_lenses"]) != len(panel["reviewers"]):
            raise ValueError(f"axis/lens assignments must cover every reviewer: {panel['id']}")
        derived_required = list(dict.fromkeys(
            item["axis"] for item in panel["axes_lenses"]
        ))
        configured_required = source_panel.get("required_axes")
        if configured_required is not None and configured_required != derived_required:
            raise ValueError(
                f"required_axes must match axes_lenses for panel: {panel['id']}"
            )
        panel["required_axes"] = derived_required
        panels.append(panel)

    primary = [panel for panel in panels if panel["role"] == "primary"]
    if len(primary) < 2 or len({len(panel["reviewers"]) for panel in primary}) != 1:
        raise ValueError("primary panels must use equal reviewer counts")
    identifiers = [panel["id"] for panel in panels]
    if len(identifiers) != len(set(identifiers)):
        raise ValueError("comparison panel IDs must be unique")
    source["panels"] = panels
    return source
