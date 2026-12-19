"""Load the public evaluation case manifests (never their hidden oracles)."""

import json
from pathlib import Path
import re
import sys


_ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def load_case(case_dir):
    case_dir = Path(case_dir)
    with (case_dir / "case.json").open(encoding="utf-8") as stream:
        case = json.load(stream)
    if case.get("schema_version") != 1:
        raise ValueError(f"unsupported case schema: {case_dir}")
    if not _ID.fullmatch(case["id"]) or case["id"] != case_dir.name:
        raise ValueError(f"invalid or mismatched case ID: {case_dir}")
    if case["kind"] not in {"defective", "clean", "trap"}:
        raise ValueError(f"unknown case kind: {case['id']}")
    if not case["allowed_inputs"]:
        raise ValueError(f"case has no allowed inputs: {case['id']}")
    for relative in case["allowed_inputs"]:
        path = Path(relative)
        if path.is_absolute() or ".." in path.parts or relative != path.as_posix():
            raise ValueError(f"unsafe allowed input {relative!r}: {case['id']}")
        if relative in {"case.json", "oracle.json", "validate.py"}:
            raise ValueError(
                f"evaluation artifact cannot be an allowed input: {case['id']}: {relative}"
            )
        if not any((case_dir / tree / path).is_file() for tree in (".", "base", "changed")):
            raise ValueError(f"allowed input is absent from the case: {case['id']}: {relative}")
    if not (case_dir / "validate.py").is_file():
        raise ValueError(f"case has no validation script: {case['id']}")
    validation = list(case["validation"])
    if not validation:
        raise ValueError(f"case has no validation command: {case['id']}")
    case["validation"] = [sys.executable if part == "{python}" else part for part in validation]
    return case


def load_cases(cases_dir):
    cases_dir = Path(cases_dir)
    cases = [load_case(path) for path in sorted(cases_dir.iterdir()) if path.is_dir()]
    identifiers = [case["id"] for case in cases]
    if len(identifiers) != len(set(identifiers)):
        raise ValueError("duplicate evaluation case IDs")
    return cases
