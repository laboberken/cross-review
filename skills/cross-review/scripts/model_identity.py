#!/usr/bin/env python3
"""Declare panel model diversity from requested and runtime identity evidence."""

import argparse
import copy
import json
from pathlib import Path
import sys
import tempfile


EVIDENCE_ERRORS = (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError)


def load_json(path):
    with Path(path).open(encoding="utf-8") as stream:
        return json.load(stream)


def family_registry(path):
    document = load_json(path)
    if document.get("schema_version") != 1:
        raise ValueError("unsupported family registry schema_version")
    version = document["registry_version"]
    families = {
        (entry["provider"], entry["model"]): entry["family"]
        for entry in document["models"]
    }
    return version, families


def opencode_run_sessions(path):
    sessions = []
    with Path(path).open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            event = json.loads(line)
            session = event.get("sessionID")
            if session and session not in sessions:
                sessions.append(session)
    return sessions


def opencode_session_identities(path, expected_session):
    document = load_json(path)
    if document["info"]["id"] != expected_session:
        return [], "session-mismatch"

    identities = []
    for message in document.get("messages", []):
        if message.get("type") != "assistant":
            continue
        model = message.get("model")
        if not isinstance(model, dict):
            continue
        if "providerID" not in model or "id" not in model:
            continue
        identity = {
            "provider": model["providerID"],
            "model": model["id"],
            "variant": model.get("variant"),
        }
        if identity not in identities:
            identities.append(identity)
    return identities, "parsed" if identities else "no-actual-identity"


def codex_run_sessions(path):
    sessions = []
    with Path(path).open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            event = json.loads(line)
            if event.get("type") == "thread.started" and event.get("thread_id"):
                if event["thread_id"] not in sessions:
                    sessions.append(event["thread_id"])
    return sessions


def codex_session_identities(path, expected_session):
    metadata = []
    models = []
    with Path(path).open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            event = json.loads(line)
            payload = event.get("payload", {})
            if event.get("type") == "session_meta":
                metadata.append(payload)
            elif event.get("type") == "turn_context" and payload.get("model"):
                if payload["model"] not in models:
                    models.append(payload["model"])

    if len(metadata) != 1:
        return [], "session-metadata-conflict" if metadata else "no-actual-identity"
    session = metadata[0].get("id", metadata[0].get("session_id"))
    if session != expected_session:
        return [], "session-mismatch"
    provider = metadata[0].get("model_provider")
    if not provider:
        return [], "no-actual-identity"
    identities = [
        {"provider": provider, "model": model, "variant": None} for model in models
    ]
    return identities, "parsed" if identities else "no-actual-identity"


def requested_conflict(requested, actual):
    if not requested:
        return None
    for field in ("provider", "model", "variant"):
        if (
            requested.get(field) is not None
            and actual.get(field) is not None
            and requested.get(field) != actual.get(field)
        ):
            return {
                "kind": "requested-vs-actual",
                "requested": copy.deepcopy(requested),
                "actual": copy.deepcopy(actual),
            }
    return None


def declare(panel, registry_version, families):
    participants = []
    for source in panel["participants"]:
        participant = copy.deepcopy(source)
        launch_session = participant.get("session_id")
        evidence_sources = participant.get("runtime_evidence", [])
        run_sessions = {}
        parse_errors = {}
        for index, evidence in enumerate(evidence_sources):
            try:
                if evidence.get("format") == "opencode-jsonl":
                    run_sessions[index] = opencode_run_sessions(evidence["path"])
                elif evidence.get("format") == "codex-jsonl":
                    run_sessions[index] = codex_run_sessions(evidence["path"])
            except EVIDENCE_ERRORS as error:
                run_sessions[index] = []
                parse_errors[index] = error
        discovered_sessions = {
            session for sessions in run_sessions.values() for session in sessions
        }
        if participant.get("session_id") is None and len(discovered_sessions) == 1:
            participant["session_id"] = next(iter(discovered_sessions))
        session_conflict = bool(discovered_sessions) and (
            len(discovered_sessions) > 1
            or (
                launch_session is not None
                and discovered_sessions != {launch_session}
            )
        )

        identities = []
        evidence_records = []
        for index, evidence in enumerate(evidence_sources):
            record = copy.deepcopy(evidence)
            try:
                if index in parse_errors:
                    raise parse_errors[index]
                if evidence.get("format") in ("opencode-jsonl", "codex-jsonl"):
                    extracted = []
                    record["session_ids"] = run_sessions[index]
                    status = "parsed" if run_sessions[index] else "no-session-id"
                elif evidence.get("format") == "opencode-session":
                    extracted, status = opencode_session_identities(
                        evidence["path"], participant.get("session_id")
                    )
                elif evidence.get("format") == "codex-session":
                    extracted, status = codex_session_identities(
                        evidence["path"], participant.get("session_id")
                    )
                else:
                    extracted, status = [], "unsupported-format"
            except EVIDENCE_ERRORS as error:
                extracted, status = [], "invalid-evidence"
                record["error"] = str(error)
            record["status"] = status
            record["identities"] = extracted
            evidence_records.append(record)
            for identity in extracted:
                if identity not in identities:
                    identities.append(identity)

        participant["runtime_evidence"] = evidence_records
        has_one_identity = len(identities) == 1 and not session_conflict
        participant["actual"] = identities[0] if has_one_identity else None
        participant["family"] = (
            families.get((identities[0]["provider"], identities[0]["model"]))
            if has_one_identity
            else None
        )
        participant["conflicts"] = []
        if session_conflict:
            participant["conflicts"].append(
                {
                    "kind": "session-id",
                    "launch": launch_session,
                    "runtime": sorted(discovered_sessions),
                }
            )
        if len(identities) > 1:
            participant["conflicts"].append(
                {"kind": "runtime-identities", "identities": copy.deepcopy(identities)}
            )
        if participant["actual"] is not None:
            conflict = requested_conflict(
                participant.get("requested"), participant["actual"]
            )
            if conflict:
                participant["conflicts"].append(conflict)
        participants.append(participant)

    known_families = {
        participant["family"]
        for participant in participants
        if participant["role"] == "reviewer" and participant["family"] is not None
    }
    controllers = [
        participant for participant in participants if participant["role"] == "controller"
    ]
    reviewers = [
        participant for participant in participants if participant["role"] == "reviewer"
    ]
    declaration = "CROSS-MODEL UNVERIFIED"
    all_identities_known = (
        len(controllers) == 1
        and bool(reviewers)
        and all(participant["family"] for participant in participants)
    )
    if all_identities_known:
        declaration = "SAME-FAMILY"
        if all(
            reviewer["family"] != controllers[0]["family"] for reviewer in reviewers
        ):
            declaration = "CROSS-MODEL VERIFIED"

    return {
        "schema_version": 1,
        "registry_version": registry_version,
        "declaration": declaration,
        "reviewer_families": sorted(known_families),
        "reviewer_family_count": len(known_families),
        "reviewer_families_line": f"REVIEWER FAMILIES: {len(known_families)}",
        "participants": participants,
    }


def main(argv=None):
    default_registry = Path(__file__).resolve().parents[1] / "references" / "model-families.json"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", help="JSON panel launch and evidence records")
    parser.add_argument(
        "--registry",
        default=default_registry,
        help="versioned family registry JSON (default: shipped registry)",
    )
    parser.add_argument("--output", help="write stable UTF-8 JSON to this file")
    args = parser.parse_args(argv)

    try:
        registry_version, families = family_registry(args.registry)
        result = declare(load_json(args.panel), registry_version, families)
        payload = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode("utf-8")
        if args.output:
            output = Path(args.output)
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(
                    dir=output.parent,
                    prefix=f".{output.name}.",
                    suffix=".tmp",
                    delete=False,
                ) as stream:
                    temporary = Path(stream.name)
                    stream.write(payload)
                temporary.replace(output)
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
        else:
            sys.stdout.buffer.write(payload)
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
        print(f"model identity: {error}", file=sys.stderr)
        return 2

    return 0


if __name__ == "__main__":
    sys.exit(main())
