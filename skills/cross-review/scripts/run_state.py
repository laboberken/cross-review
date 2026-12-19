#!/usr/bin/env python3
"""Run-local Finding/Observation state for cross-review.

Standard library only. The agent remains the controller; this module owns
mechanical persistence and validation.
"""

import argparse
from copy import deepcopy
from datetime import datetime, timezone
from functools import wraps
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import uuid

import shared


SCHEMA_VERSION = 1
_RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_FINDING = re.compile(r"^\[(P[0-3])\]\s+(.+)\s+-\s+(.+):(\d+)\s*$")
_PRIOR_CLAIM = re.compile(
    r"^\s*[-*]\s+(?:(?P<finding_id>[A-Za-z][A-Za-z0-9._-]*)\s+)?"
    r"(?:\[(?P<severity>P[0-3])\]\s+)?"
    r"(?P<title>.*?)\s+[—–-]\s+"
    r"(?P<status>NOT FIXED|NOT_FIXED|UNRESOLVED|OPEN|FIXED|PARTIAL)"
    r"(?:\s+[—–-]\s+(?P<evidence>.*))?\s*$",
    re.IGNORECASE,
)
_CLAIM_STATUS = {
    "FIXED": "FIXED",
    "PARTIAL": "PARTIAL",
    "NOT FIXED": "NOT_FIXED",
    "NOT_FIXED": "NOT_FIXED",
    "UNRESOLVED": "NOT_FIXED",
    "OPEN": "NOT_FIXED",
}
_AXES = shared.AXES
_LENSES = {"skeptic", "architect", "minimalist", "undeclared"}
_EXPORT_AXES = shared.EXPORT_AXES
_VERDICTS = {"accepted", "rejected", "deferred"}
_RESOLUTIONS = {"OPEN", "PARTIAL", "NOT_FIXED", "FIXED"}
_GATE_FRESHNESS = {"FRESH", "REUSED"}
_GATE_RECORDED = {"PASS", "FAIL", "INCOMPLETE"}
_MODEL_DECLARATIONS = {
    "CROSS-MODEL VERIFIED", "SAME-FAMILY", "CROSS-MODEL UNVERIFIED",
}


class ReportFormatError(ValueError):
    """Reviewer Markdown does not satisfy the reviewer finding contract."""


def _parse_report(raw):
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ReportFormatError("report is not UTF-8") from error
    lines = text.splitlines()
    header = {"axis": "undeclared", "lens": "undeclared", "covered": "", "not_covered": ""}
    body_start = 0
    if lines and lines[0].startswith("AXIS:"):
        if len(lines) < 3 or not lines[1].startswith("COVERED:") or not lines[2].startswith("NOT COVERED:"):
            raise ReportFormatError("incomplete axis/lens header")
        axis_lens = lines[0].split("|")
        if len(axis_lens) != 2 or not axis_lens[1].strip().startswith("LENS:"):
            raise ReportFormatError("malformed axis/lens header")
        header = {
            "axis": axis_lens[0][5:].strip(),
            "lens": axis_lens[1].strip()[5:].strip(),
            "covered": lines[1][8:].strip(),
            "not_covered": lines[2][12:].strip(),
        }
        if header["axis"] not in _AXES or header["lens"] not in _LENSES:
            raise ReportFormatError("unknown axis or lens")
        body_start = 3

    entries = []
    claims = []
    current = None
    saw_no_findings = False
    for line in lines[body_start:]:
        claim_match = _PRIOR_CLAIM.fullmatch(line)
        if claim_match:
            current = None
            finding_id = claim_match.group("finding_id")
            if not finding_id:
                raise ReportFormatError(
                    "prior finding claim is missing a controller-issued Finding ID"
                )
            claim_text = " ".join(claim_match.group("status").split()).upper()
            evidence = (claim_match.group("evidence") or "").strip()
            if not evidence:
                raise ReportFormatError(
                    f"prior finding claim has no evidence: {finding_id}"
                )
            claims.append({
                "finding_id": finding_id,
                "severity": claim_match.group("severity"),
                "title": claim_match.group("title").strip(),
                "claim_status": _CLAIM_STATUS[claim_text],
                "claim_text": claim_text,
                "location": None,
                "evidence": evidence,
            })
            continue
        match = _FINDING.fullmatch(line)
        if match:
            current = {
                "severity": match.group(1),
                "title": match.group(2).strip(),
                "location": {"path": match.group(3), "line": int(match.group(4))},
                "evidence_lines": [],
            }
            entries.append(current)
        elif re.match(r"^\[P[^]]*\]", line):
            raise ReportFormatError(f"malformed finding entry: {line}")
        elif line.strip() == "No findings.":
            saw_no_findings = True
        elif current is not None:
            current["evidence_lines"].append(line)
    if saw_no_findings and entries:
        raise ReportFormatError("report contains both findings and 'No findings.'")
    if not entries and not saw_no_findings:
        raise ReportFormatError("report has neither finding entries nor 'No findings.'")
    for entry in entries:
        entry["evidence"] = "\n".join(entry.pop("evidence_lines")).strip()
        if not entry["evidence"]:
            raise ReportFormatError(f"finding has no evidence: {entry['title']}")
    return header, entries, claims


def _header_prefix(raw):
    """Best-effort coverage labels for a malformed report; never guesses."""
    header = {"axis": "undeclared", "lens": "undeclared", "covered": "", "not_covered": ""}
    try:
        lines = raw.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        return header
    if len(lines) >= 3 and lines[0].startswith("AXIS:") and "| LENS:" in lines[0]:
        axis, lens = lines[0].split("|", 1)
        axis = axis[5:].strip()
        lens = lens.strip()[5:].strip()
        header.update({
            "axis": axis if axis in _AXES else "undeclared",
            "lens": lens if lens in _LENSES else "undeclared",
            "covered": lines[1][8:].strip() if lines[1].startswith("COVERED:") else "",
            "not_covered": lines[2][12:].strip() if lines[2].startswith("NOT COVERED:") else "",
        })
    return header


def _parse_report_pipeline(raw):
    """Parse reviewer Markdown once; return fallback header and error on failure."""
    try:
        header, entries, claims = _parse_report(raw)
        return header, entries, claims, None
    except ReportFormatError as error:
        return _header_prefix(raw), [], [], str(error)


def _atomic_write_bytes(path, content):
    """Replace *path* atomically, leaving the old file intact on failure."""
    return shared.atomic_write_bytes(path, content, replace=os.replace)


def _json_bytes(data):
    return (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _git_run(repository, *arguments, env=None):
    return subprocess.run(
        ("git", "-C", str(repository), *arguments),
        capture_output=True, text=True, env=env,
    )


def _verify_git_tree(repository, value, label):
    """Require *value* to resolve to an existing Git tree object."""
    if (
        not isinstance(value, str)
        or not value.strip()
        or value != value.strip()
        or value.startswith("-")
    ):
        raise ValueError(f"{label} must be an existing git tree object: {value!r}")
    result = _git_run(
        repository, "rev-parse", "--verify", "--quiet", f"{value}^{{tree}}",
    )
    if result.returncode != 0 or not result.stdout.strip():
        raise ValueError(f"{label} is not an existing git tree object: {value}")
    return result.stdout.strip()


def _git_changed_paths(repository, before, after):
    """Return the real changed paths between two existing Git tree objects."""
    _verify_git_tree(repository, before, "previous snapshot")
    _verify_git_tree(repository, after, "new snapshot")
    result = _git_run(repository, "diff", "--name-only", before, after)
    if result.returncode != 0:
        detail = result.stderr.strip() or f"exit {result.returncode}"
        raise ValueError(f"cannot compute Git diff {before} {after}: {detail}")
    return sorted({
        line for line in result.stdout.splitlines() if line.strip()
    })


def _worktree_snapshot(repository):
    """Snapshot the working tree as a tree object using a throwaway index."""
    descriptor, temporary = tempfile.mkstemp(prefix="cr-worktree-index-")
    os.close(descriptor)
    index_path = Path(temporary)
    try:
        env = os.environ.copy()
        env["GIT_INDEX_FILE"] = str(index_path)
        steps = (
            ("read-tree", "HEAD"),
            ("add", "-A"),
            ("write-tree",),
        )
        output = ""
        for step in steps:
            result = _git_run(repository, *step, env=env)
            if result.returncode != 0:
                detail = result.stderr.strip() or result.stdout.strip() or f"exit {result.returncode}"
                return None, f"cannot snapshot working tree ({' '.join(step)}): {detail}"
            output = result.stdout.strip()
        return output, None
    finally:
        index_path.unlink(missing_ok=True)


def _transactional(method):
    """Roll back memory as well as disk when an atomic state write fails."""
    @wraps(method)
    def guarded(self, *args, **kwargs):
        previous = deepcopy(self._data)
        try:
            return method(self, *args, **kwargs)
        except BaseException:
            self._data = previous
            raise
    return guarded


class RunState:
    """A single run's structured state, persisted below its git directory."""

    def __init__(self, run_dir, data):
        self.run_dir = Path(run_dir)
        self._data = data

    @property
    def data(self):
        """Return a snapshot so callers cannot mutate persisted state directly."""
        return deepcopy(self._data)

    def _save(self):
        _atomic_write_bytes(self.run_dir / "run.json", _json_bytes(self._data))

    @staticmethod
    def _normalize_required_axes(required_axes):
        if required_axes is None:
            required_axes = ["correctness"]
        if isinstance(required_axes, str) or not isinstance(required_axes, (list, tuple)):
            raise ValueError("required_axes must be a list of review axes")
        normalized = []
        for axis in required_axes:
            if axis not in shared.REVIEW_AXES:
                raise ValueError(f"unknown required axis: {axis}")
            if axis not in normalized:
                normalized.append(axis)
        if not normalized:
            raise ValueError("at least one required axis is required")
        return normalized

    @classmethod
    def initialize(
        cls, repository, original_base, original_snapshot, run_id=None, fix=False,
        required_axes=None,
    ):
        repository = Path(repository).resolve()
        result = subprocess.run(
            ("git", "-C", str(repository), "rev-parse", "--absolute-git-dir"),
            check=True, capture_output=True, text=True,
        )
        git_dir = Path(result.stdout.strip()).resolve()
        _verify_git_tree(repository, original_base, "original base")
        _verify_git_tree(repository, original_snapshot, "original snapshot")
        normalized_required_axes = cls._normalize_required_axes(required_axes)
        runs_dir = git_dir / "cross-review" / "runs"
        runs_dir.mkdir(parents=True, exist_ok=True)

        requested_id = run_id is not None
        while True:
            candidate = run_id or (
                datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
                + "-"
                + uuid.uuid4().hex[:12]
            )
            if not _RUN_ID.fullmatch(candidate):
                raise ValueError("run ID must contain only letters, digits, '.', '_' or '-'")
            run_dir = runs_dir / candidate
            try:
                run_dir.mkdir()
                break
            except FileExistsError:
                if requested_id:
                    raise

        data = {
            "schema_version": SCHEMA_VERSION,
            "run_id": candidate,
            "repository": str(repository),
            "mode": "review-fix" if fix else "review-only",
            "original_base": original_base,
            "original_snapshot": original_snapshot,
            "current_snapshot": original_snapshot,
            "preflight_test_command": None,
            "model_identity": None,
            "snapshots": {
                "original_base": original_base,
                "original_snapshot": original_snapshot,
            },
            "model_records": [],
            "reports": [],
            "observations": [],
            "findings": [],
            "rulings": [],
            "authorizations": [],
            "resolutions": [],
            "rounds": [],
            "gate_result": {"status": "NOT RUN"},
            "evaluation": {"required_axes": normalized_required_axes},
            "next_observation_id": 1,
            "next_finding_id": 1,
            "next_authorization_id": 1,
        }
        state = cls(run_dir, data)
        try:
            state._save()
        except BaseException:
            run_dir.rmdir()
            raise
        return state

    def _next_id(self, kind, prefix):
        key = f"next_{kind}_id"
        value = self._data[key]
        self._data[key] = value + 1
        return f"{prefix}{value:04d}"

    def _report(self, report_id):
        for report in self._data["reports"]:
            if report["id"] == report_id:
                return report
        return None

    def _observation(self, observation_id):
        for observation in self._data["observations"]:
            if observation["id"] == observation_id:
                return observation
        raise ValueError(f"unknown observation: {observation_id}")

    def _finding(self, finding_id):
        for finding in self._data["findings"]:
            if finding["id"] == finding_id:
                return finding
        raise ValueError(f"unknown finding: {finding_id}")

    @_transactional
    def record_incomplete(
        self, reviewer, round_number, axis, lens, kind, reason, raw=None, header=None,
    ):
        """Record absent or unusable evidence without turning it into a clean review."""
        if kind not in {"missing", "malformed", "timeout"}:
            raise ValueError(f"unknown incomplete reason: {kind}")
        if axis not in _AXES or lens not in _LENSES:
            raise ValueError("unknown axis or lens")
        if not reviewer or not reason:
            raise ValueError("reviewer and incomplete reason are required")
        if not isinstance(round_number, int) or round_number < 1:
            raise ValueError("round must be a positive integer")
        if raw is not None and not isinstance(raw, bytes):
            raise TypeError("raw report must be bytes")
        header = header or {"covered": "", "not_covered": ""}
        digest_input = (
            reviewer.encode("utf-8") + b"\0" + str(round_number).encode()
            + b"\0" + kind.encode() + b"\0" + reason.encode("utf-8") + b"\0" + (raw or b"")
        )
        report_id = f"R{hashlib.sha256(digest_input).hexdigest()[:16]}"
        existing = self._report(report_id)
        if existing is not None:
            return deepcopy(existing)
        relative_path = None
        raw_sha256 = None
        if raw is not None:
            relative_path = Path(f"round-{round_number}") / f"report-{report_id}.md"
            _atomic_write_bytes(self.run_dir / relative_path, raw)
            raw_sha256 = hashlib.sha256(raw).hexdigest()
        observation_id = self._next_id("observation", "O")
        observation = {
            "id": observation_id,
            "report_id": report_id,
            "reviewer": reviewer,
            "round": round_number,
            "axis": axis,
            "lens": lens,
            "covered": header.get("covered", ""),
            "not_covered": header.get("not_covered", ""),
            "severity": None,
            "title": f"Incomplete reviewer evidence: {kind}",
            "location": None,
            "evidence": reason,
            "validity": "incomplete",
            "incomplete_reason": kind,
            "raw_path": relative_path.as_posix() if relative_path else None,
            "raw_sha256": raw_sha256,
        }
        self._data["observations"].append(observation)
        report = {
            "id": report_id,
            "reviewer": reviewer,
            "round": round_number,
            "axis": axis,
            "lens": lens,
            "covered": header.get("covered", ""),
            "not_covered": header.get("not_covered", ""),
            "status": "incomplete",
            "incomplete_reason": kind,
            "error": reason,
            "raw_path": observation["raw_path"],
            "raw_sha256": raw_sha256,
            "observation_ids": [observation_id],
        }
        self._data["reports"].append(report)
        for round_state in self._data["rounds"]:
            if round_state["round"] == round_number:
                round_state["report_ids"].append(report_id)
                break
        else:
            self._data["rounds"].append({"round": round_number, "report_ids": [report_id]})
        self._data["rounds"].sort(key=lambda item: item["round"])
        self._save()
        return deepcopy(report)

    @_transactional
    def import_report(self, reviewer, round_number, raw):
        """Preserve and parse one reviewer Markdown report."""
        if not isinstance(raw, bytes):
            raise TypeError("raw report must be bytes")
        if not isinstance(round_number, int) or round_number < 1:
            raise ValueError("round must be a positive integer")
        if not reviewer:
            raise ValueError("reviewer is required")
        header, entries, claims, error = _parse_report_pipeline(raw)
        if error is None:
            known_findings = {item["id"] for item in self._data["findings"]}
            for claim in claims:
                if claim["finding_id"] not in known_findings:
                    error = (
                        "prior finding claim references unknown Finding: "
                        f"{claim['finding_id']}"
                    )
                    break
        if error is not None:
            return self.record_incomplete(
                reviewer, round_number, header["axis"], header["lens"],
                "malformed", error, raw=raw, header=header,
            )
        digest = hashlib.sha256(
            reviewer.encode("utf-8") + b"\0" + str(round_number).encode() + b"\0" + raw
        ).hexdigest()
        report_id = f"R{digest[:16]}"
        existing = self._report(report_id)
        if existing is not None:
            return deepcopy(existing)
        relative_path = Path(f"round-{round_number}") / f"report-{report_id}.md"
        _atomic_write_bytes(self.run_dir / relative_path, raw)

        raw_sha256 = hashlib.sha256(raw).hexdigest()
        observation_ids = self._store_valid_observations(
            reviewer, report_id, round_number, header, entries,
            relative_path.as_posix(), raw_sha256,
        )
        claim_ids = self._store_claim_observations(
            reviewer, report_id, round_number, header, claims,
            relative_path.as_posix(), raw_sha256,
        )
        report = {
            "id": report_id,
            "reviewer": reviewer,
            "round": round_number,
            **header,
            "status": "complete",
            "raw_path": relative_path.as_posix(),
            "raw_sha256": raw_sha256,
            "observation_ids": observation_ids + claim_ids,
            "claim_observation_ids": claim_ids,
        }
        self._data["reports"].append(report)
        for round_state in self._data["rounds"]:
            if round_state["round"] == round_number:
                round_state["report_ids"].append(report_id)
                break
        else:
            self._data["rounds"].append({"round": round_number, "report_ids": [report_id]})
        self._data["rounds"].sort(key=lambda item: item["round"])
        self._save()
        return deepcopy(report)

    @_transactional
    def create_finding(self, observation_ids):
        """Create a controller-owned identity for the supplied observations."""
        observation_ids = list(dict.fromkeys(observation_ids))
        if not observation_ids:
            raise ValueError("a finding needs at least one observation")
        for observation_id in observation_ids:
            observation = self._observation(observation_id)
            if observation["validity"] != "valid":
                raise ValueError("incomplete observations cannot become findings")
            if observation.get("kind") == "prior_finding_claim":
                raise ValueError("prior finding claims belong to an existing Finding")
        owners = {
            finding["id"]: finding
            for finding in self._data["findings"]
            if any(item in finding["observation_ids"] for item in observation_ids)
        }
        if len(owners) == 1 and all(
            item in next(iter(owners.values()))["observation_ids"]
            for item in observation_ids
        ):
            return deepcopy(next(iter(owners.values())))
        if owners:
            raise ValueError("observations already belong to different findings")
        finding = {
            "id": self._next_id("finding", "F"),
            "observation_ids": [],
            "source_finding_ids": [],
            "split_reason": None,
            "split_observation_ids": None,
            "merged_into": None,
            "merge_reason": None,
        }
        self._data["findings"].append(finding)
        self._associate(finding, observation_ids)
        self._save()
        return deepcopy(finding)

    def _store_valid_observations(
        self, reviewer, report_id, round_number, header, entries,
        raw_path, raw_sha256, phase=None,
    ):
        observation_ids = []
        for entry in entries:
            observation_id = self._next_id("observation", "O")
            observation_ids.append(observation_id)
            record = {
                "id": observation_id,
                "report_id": report_id,
                "reviewer": reviewer,
                "round": round_number,
            }
            if phase is not None:
                record["phase"] = phase
            record.update(header)
            record.update(entry)
            record.update({
                "validity": "valid",
                "raw_path": raw_path,
                "raw_sha256": raw_sha256,
            })
            self._data["observations"].append(record)
        return observation_ids

    def _store_claim_observations(
        self, reviewer, report_id, round_number, header, claims,
        raw_path, raw_sha256, phase=None,
    ):
        observation_ids = []
        findings = {item["id"]: item for item in self._data["findings"]}
        for claim in claims:
            observation_id = self._next_id("observation", "O")
            observation_ids.append(observation_id)
            record = {
                "id": observation_id,
                "report_id": report_id,
                "reviewer": reviewer,
                "round": round_number,
            }
            if phase is not None:
                record["phase"] = phase
            record.update(header)
            record.update({
                "kind": "prior_finding_claim",
                "finding_id": claim["finding_id"],
                "claim_status": claim["claim_status"],
                "claim_text": claim["claim_text"],
                "severity": claim["severity"],
                "title": claim["title"],
                "location": None,
                "evidence": claim["evidence"],
                "validity": "valid",
                "raw_path": raw_path,
                "raw_sha256": raw_sha256,
            })
            self._data["observations"].append(record)
            finding = findings.get(claim["finding_id"])
            if finding is not None and observation_id not in finding["observation_ids"]:
                finding["observation_ids"].append(observation_id)
        return observation_ids

    def _associate(self, finding, observation_ids):
        for other in self._data["findings"]:
            if other["id"] == finding["id"]:
                continue
            other["observation_ids"] = [
                item for item in other["observation_ids"] if item not in observation_ids
            ]
        for observation_id in observation_ids:
            self._observation(observation_id)
            if observation_id not in finding["observation_ids"]:
                finding["observation_ids"].append(observation_id)

    @_transactional
    def associate(self, finding_id, observation_ids):
        """Re-associate observations without changing their immutable content."""
        finding = self._finding(finding_id)
        self._associate(finding, list(dict.fromkeys(observation_ids)))
        self._save()
        return deepcopy(finding)

    @_transactional
    def merge_findings(self, target_id, source_ids, reason):
        """Merge by re-association, retaining source identities and observations."""
        if not reason:
            raise ValueError("a merge reason is required")
        target = self._finding(target_id)
        source_ids = list(dict.fromkeys(source_ids))
        if not source_ids or target_id in source_ids:
            raise ValueError("merge sources must be non-empty and differ from the target")
        sources = [self._finding(item) for item in source_ids]
        if all(
            source["merged_into"] == target_id and source["merge_reason"] == reason
            for source in sources
        ):
            return deepcopy(target)
        for source in sources:
            if source["merged_into"] is not None:
                raise ValueError(f"finding already merged: {source['id']}")
        for source in sources:
            self._associate(target, source["observation_ids"])
            source["merged_into"] = target_id
            source["merge_reason"] = reason
            if source["id"] not in target["source_finding_ids"]:
                target["source_finding_ids"].append(source["id"])
        self._save()
        return deepcopy(target)

    @_transactional
    def split_finding(self, source_id, observation_ids, reason):
        """Split observations to a fresh ID linked to the source and reason."""
        if not reason:
            raise ValueError("a split reason is required")
        observation_ids = list(dict.fromkeys(observation_ids))
        if not observation_ids:
            raise ValueError("a split needs at least one observation")
        for finding in self._data["findings"]:
            if (
                finding["source_finding_ids"] == [source_id]
                and finding["split_reason"] == reason
                and finding["split_observation_ids"] == observation_ids
            ):
                return deepcopy(finding)
        source = self._finding(source_id)
        if any(item not in source["observation_ids"] for item in observation_ids):
            raise ValueError("split observations must belong to the source finding")
        finding = {
            "id": self._next_id("finding", "F"),
            "observation_ids": [],
            "source_finding_ids": [source_id],
            "split_reason": reason,
            "split_observation_ids": observation_ids,
            "merged_into": None,
            "merge_reason": None,
        }
        self._data["findings"].append(finding)
        self._associate(finding, observation_ids)
        self._save()
        return deepcopy(finding)

    @_transactional
    def record_ruling(self, finding_id, axis, verdict, reason):
        """Record the controller's independent ruling for one finding and axis."""
        self._finding(finding_id)
        if axis not in shared.REVIEW_AXES:
            raise ValueError(f"unknown ruling axis: {axis}")
        if verdict not in _VERDICTS:
            raise ValueError(f"unknown ruling verdict: {verdict}")
        if not reason:
            raise ValueError("a ruling reason is required")
        for ruling in self._data["rulings"]:
            if ruling["finding_id"] == finding_id and ruling["axis"] == axis:
                ruling.update({"verdict": verdict, "reason": reason})
                break
        else:
            self._data["rulings"].append({
                "finding_id": finding_id,
                "axis": axis,
                "verdict": verdict,
                "reason": reason,
            })
        if verdict == "accepted" and not any(
            item["finding_id"] == finding_id for item in self._data["resolutions"]
        ):
            self._data["resolutions"].append({
                "finding_id": finding_id,
                "status": "OPEN",
                "evidence": "accepted; awaiting an authorized fix",
                "snapshot": self._data["original_snapshot"],
                "authorization_id": None,
                "changed_paths": [],
            })
        self._save()
        return deepcopy(next(
            item for item in self._data["rulings"]
            if item["finding_id"] == finding_id and item["axis"] == axis
        ))

    @_transactional
    def record_authorization(self, finding_ids, paths, intent):
        """Record user permission for current accepted findings and exact paths."""
        if self._data["mode"] != "review-fix":
            raise ValueError("Fix Authorization requires review-fix mode (--fix)")
        finding_ids = sorted(set(finding_ids))
        paths = sorted(set(paths))
        if not finding_ids or not paths or any(not path for path in paths):
            raise ValueError("authorization findings and modification paths are required")
        if not intent:
            raise ValueError("authorization intent is required")
        for finding_id in finding_ids:
            self._finding(finding_id)
            if not any(
                ruling["finding_id"] == finding_id and ruling["verdict"] == "accepted"
                for ruling in self._data["rulings"]
            ):
                raise ValueError("authorization requires an accepted finding")
        for authorization in self._data["authorizations"]:
            if (
                authorization["finding_ids"] == finding_ids
                and authorization["paths"] == paths
                and authorization["intent"] == intent
            ):
                return deepcopy(authorization)
        authorization = {
            "id": self._next_id("authorization", "A"),
            "finding_ids": finding_ids,
            "paths": paths,
            "intent": intent,
        }
        self._data["authorizations"].append(authorization)
        self._save()
        return deepcopy(authorization)

    @_transactional
    def record_resolution(
        self, finding_id, status, evidence, snapshot,
        authorization_id=None, changed_paths=None,
    ):
        """Record controller-confirmed, snapshot-backed resolution evidence."""
        self._finding(finding_id)
        if status not in _RESOLUTIONS:
            raise ValueError(f"unknown resolution: {status}")
        if not evidence or not snapshot:
            raise ValueError("resolution evidence and snapshot are required")
        if not any(
            item["finding_id"] == finding_id and item["verdict"] == "accepted"
            for item in self._data["rulings"]
        ):
            raise ValueError("only an accepted finding can have a resolution")
        changed_paths = sorted(set(changed_paths or []))
        if status != "OPEN":
            if self._data["mode"] != "review-fix":
                raise ValueError("review-only runs cannot record fix resolutions")
            if not authorization_id:
                raise ValueError("a fix resolution requires an authorization")
            authorization = next(
                (item for item in self._data["authorizations"]
                 if item["id"] == authorization_id),
                None,
            )
            if authorization is None:
                raise ValueError(f"unknown authorization: {authorization_id}")
            if finding_id not in authorization["finding_ids"]:
                raise ValueError(f"finding is not authorized: {finding_id}")
            if not changed_paths:
                raise ValueError("changed paths are required for a fix resolution")
            if any(path not in authorization["paths"] for path in changed_paths):
                raise ValueError("changed paths outside authorized paths require reauthorization")
            repository = self._data.get("repository")
            if not repository or not Path(repository).is_dir():
                raise ValueError("repository path is unavailable for the resolution snapshot")
            _verify_git_tree(repository, snapshot, "resolution snapshot")
            previous_snapshot = self._data.get(
                "current_snapshot", self._data["original_snapshot"],
            )
            actual_paths = _git_changed_paths(repository, previous_snapshot, snapshot)
            if actual_paths != changed_paths:
                raise ValueError(
                    "resolution changed paths must match the actual snapshot diff: "
                    f"recorded {changed_paths}, actual {actual_paths}"
                )
        else:
            repository = self._data.get("repository")
            if not repository or not Path(repository).is_dir():
                raise ValueError("repository path is unavailable for the resolution snapshot")
            _verify_git_tree(repository, snapshot, "resolution snapshot")
            authorization_id = None
            changed_paths = []
        for resolution in self._data["resolutions"]:
            if resolution["finding_id"] == finding_id:
                resolution.update({
                    "status": status,
                    "evidence": evidence,
                    "snapshot": snapshot,
                    "authorization_id": authorization_id,
                    "changed_paths": changed_paths,
                })
                break
        else:
            self._data["resolutions"].append({
                "finding_id": finding_id,
                "status": status,
                "evidence": evidence,
                "snapshot": snapshot,
                "authorization_id": authorization_id,
                "changed_paths": changed_paths,
            })
        if status != "OPEN":
            self._data["current_snapshot"] = snapshot
        gate = self._data.get("gate_result") or {}
        if gate.get("status") in _GATE_RECORDED and gate.get("snapshot") != snapshot:
            self._invalidate_gate_locked(
                "resolution snapshot changed after Integration Gate", snapshot,
            )
        self._save()
        return deepcopy(next(
            item for item in self._data["resolutions"]
            if item["finding_id"] == finding_id
        ))

    def _invalidate_gate_locked(self, reason, snapshot):
        gate = self._data.get("gate_result") or {}
        if gate.get("status") not in _GATE_RECORDED:
            return
        self._data["gate_result"] = {
            "status": "NOT RUN",
            "invalidated": {
                "previous_status": gate.get("status"),
                "previous_snapshot": gate.get("snapshot"),
                "snapshot": snapshot,
                "reason": reason,
            },
        }

    def _code_changed(self):
        return any(item["status"] != "OPEN" for item in self._data["resolutions"])

    @staticmethod
    def _freshness(value):
        if not isinstance(value, str):
            raise ValueError("freshness must be FRESH or REUSED")
        normalized = value.upper()
        if normalized not in _GATE_FRESHNESS:
            raise ValueError("freshness must be FRESH or REUSED")
        return normalized

    def _validate_snapshot(self, snapshot, label="snapshot"):
        repository = self._data.get("repository")
        if not repository or not Path(repository).is_dir():
            raise ValueError("repository path is unavailable for snapshot validation")
        return _verify_git_tree(repository, snapshot, label)

    def _invalidate_gate_for_new_evidence_locked(self, snapshot):
        gate = self._data.get("gate_result") or {}
        if gate.get("status") in _GATE_RECORDED and gate.get("snapshot") == snapshot:
            self._invalidate_gate_locked(
                "new Integration Gate evidence recorded", snapshot,
            )

    @_transactional
    def record_preflight_test_command(self, command):
        """Record the complete project test command verified during preflight."""
        if not isinstance(command, str) or not command.strip():
            raise ValueError("complete project test command is required")
        command = command.strip()
        previous = self._data.get("preflight_test_command")
        if previous == command:
            return {"test_command": command}
        self._data["preflight_test_command"] = command
        if (
            previous is not None
            and (self._data.get("gate_result") or {}).get("status") in _GATE_RECORDED
        ):
            self._invalidate_gate_locked(
                "test command changed after Integration Gate", None,
            )
        self._save()
        return {"test_command": command}

    @staticmethod
    def _gate_digest(reviewer, snapshot, freshness, kind, reason, raw):
        return hashlib.sha256(
            b"\0".join((
                b"gate", reviewer.encode("utf-8"), snapshot.encode("utf-8"),
                freshness.encode("utf-8"), kind.encode("utf-8"),
                (reason or "").encode("utf-8"), raw or b"",
            ))
        ).hexdigest()[:16]

    def _store_gate_incomplete(
        self, reviewer, snapshot, freshness, kind, reason, raw, header,
    ):
        report_id = "R" + self._gate_digest(
            reviewer, snapshot, freshness, kind, reason, raw,
        )
        existing = self._report(report_id)
        if existing is not None:
            return deepcopy(existing), False
        relative_path = None
        raw_sha256 = None
        if raw is not None:
            relative_path = Path("gate") / f"report-{report_id}.md"
            _atomic_write_bytes(self.run_dir / relative_path, raw)
            raw_sha256 = hashlib.sha256(raw).hexdigest()
        header = header or {
            "axis": "undeclared", "lens": "undeclared",
            "covered": "", "not_covered": "",
        }
        report = {
            "id": report_id,
            "reviewer": reviewer,
            "round": None,
            "phase": "gate",
            "snapshot": snapshot,
            "freshness": freshness,
            **header,
            "status": "incomplete",
            "incomplete_reason": kind,
            "error": reason,
            "raw_path": relative_path.as_posix() if relative_path else None,
            "raw_sha256": raw_sha256,
            "observation_ids": [],
        }
        self._data["reports"].append(report)
        return deepcopy(report), True

    @staticmethod
    def _validate_model_identity(result):
        if not isinstance(result, dict):
            raise ValueError("model identity result must be a JSON object")
        if result.get("schema_version") != 1:
            raise ValueError("unsupported model identity schema version")
        declaration = result.get("declaration")
        if declaration not in _MODEL_DECLARATIONS:
            raise ValueError("unknown model identity declaration")
        participants = result.get("participants")
        if not isinstance(participants, list) or not participants:
            raise ValueError("model identity result needs participants")
        families = result.get("reviewer_families")
        if not isinstance(families, list) or any(
            not isinstance(item, str) for item in families
        ):
            raise ValueError("model identity reviewer_families must be strings")
        if result.get("reviewer_families_line") != f"REVIEWER FAMILIES: {len(families)}":
            raise ValueError("model identity reviewer_families_line is inconsistent")
        if (
            "reviewer_family_count" in result
            and result["reviewer_family_count"] != len(families)
        ):
            raise ValueError("model identity reviewer_family_count is inconsistent")
        roles = []
        for participant in participants:
            if not isinstance(participant, dict):
                raise ValueError("model identity participant must be an object")
            if not isinstance(participant.get("name"), str) or not participant["name"]:
                raise ValueError("model identity participant needs a name")
            if participant.get("role") not in {"controller", "reviewer"}:
                raise ValueError("model identity participant role must be controller or reviewer")
            roles.append(participant["role"])
        if roles.count("controller") != 1 or roles.count("reviewer") < 1:
            raise ValueError("model identity needs one controller and at least one reviewer")
        if declaration in {"CROSS-MODEL VERIFIED", "SAME-FAMILY"} and not all(
            participant.get("family") for participant in participants
        ):
            raise ValueError(
                "known declarations require an actual family for every participant"
            )
        return participants

    @_transactional
    def record_model_identity(self, result):
        """Record model_identity.py output without losing conflicts or evidence."""
        participants = self._validate_model_identity(result)
        if (
            self._data.get("model_identity") == result
            and self._data.get("model_records") == participants
        ):
            return deepcopy(result)
        self._data["model_identity"] = deepcopy(result)
        self._data["model_records"] = deepcopy(participants)
        self._save()
        return deepcopy(result)

    @_transactional
    def record_gate_incomplete(
        self, reviewer, snapshot, freshness, kind, reason,
    ):
        """Record missing or unusable Integration Gate reviewer evidence."""
        if kind not in {"missing", "malformed", "timeout"}:
            raise ValueError(f"unknown gate incomplete reason: {kind}")
        if not reviewer or not snapshot or not reason:
            raise ValueError("gate reviewer, snapshot and reason are required")
        freshness = self._freshness(freshness)
        self._validate_snapshot(snapshot, "gate snapshot")
        report, created = self._store_gate_incomplete(
            reviewer, snapshot, freshness, kind, reason, None, None,
        )
        if created:
            self._invalidate_gate_for_new_evidence_locked(snapshot)
            self._save()
        return report

    @_transactional
    def import_gate_report(self, reviewer, snapshot, freshness, raw):
        """Preserve and parse the single gate reviewer's Markdown report."""
        if not isinstance(raw, bytes):
            raise TypeError("raw report must be bytes")
        if not reviewer or not snapshot:
            raise ValueError("gate reviewer and snapshot are required")
        freshness = self._freshness(freshness)
        self._validate_snapshot(snapshot, "gate snapshot")
        header, entries, _claims, error = _parse_report_pipeline(raw)
        if error is not None:
            report, created = self._store_gate_incomplete(
                reviewer, snapshot, freshness, "malformed", error, raw, header,
            )
            if created:
                self._invalidate_gate_for_new_evidence_locked(snapshot)
                self._save()
            return report
        if header["axis"] != "correctness" or header["lens"] != "skeptic":
            raise ValueError("Integration Gate reviewer must be Skeptic@Correctness")
        report_id = "R" + self._gate_digest(
            reviewer, snapshot, freshness, "complete", "", raw,
        )
        existing = self._report(report_id)
        if existing is not None:
            return deepcopy(existing)
        relative_path = Path("gate") / f"report-{report_id}.md"
        _atomic_write_bytes(self.run_dir / relative_path, raw)
        raw_sha256 = hashlib.sha256(raw).hexdigest()
        observation_ids = self._store_valid_observations(
            reviewer, report_id, None, header, entries,
            relative_path.as_posix(), raw_sha256, phase="gate",
        )
        report = {
            "id": report_id,
            "reviewer": reviewer,
            "round": None,
            "phase": "gate",
            "snapshot": snapshot,
            "freshness": freshness,
            **header,
            "status": "complete",
            "raw_path": relative_path.as_posix(),
            "raw_sha256": raw_sha256,
            "observation_ids": observation_ids,
        }
        self._data["reports"].append(report)
        self._invalidate_gate_for_new_evidence_locked(snapshot)
        self._save()
        return deepcopy(report)

    def _cumulative_changed_paths(self, snapshot):
        repository = self._data.get("repository")
        if not repository or not Path(repository).is_dir():
            return None, "repository path is unavailable for the cumulative diff"
        try:
            return _git_changed_paths(
                repository, self._data["original_base"], snapshot,
            ), None
        except (OSError, ValueError) as error:
            return None, f"cumulative diff failed: {error}"

    def _run_gate_tests(self, command, snapshot, timeout):
        base_test = {
            "command": command,
            "status": "missing",
            "exit_code": None,
            "evidence_path": None,
            "output_sha256": None,
        }
        repository = self._data.get("repository")
        if not repository or not Path(repository).is_dir():
            return base_test, "repository path is unavailable for tests"

        def as_bytes(value):
            if value is None:
                return b""
            if isinstance(value, bytes):
                return value
            return value.encode("utf-8", "replace")

        output = b""
        exit_code = None
        timed_out = False
        os_error = None
        try:
            completed = subprocess.run(
                command, shell=True, cwd=repository, capture_output=True,
                timeout=timeout,
            )
            stdout = as_bytes(completed.stdout)
            stderr = as_bytes(completed.stderr)
            output = stdout + (b"\n[stderr]\n" + stderr if stderr else b"")
            exit_code = completed.returncode
        except subprocess.TimeoutExpired as error:
            stdout = as_bytes(error.stdout)
            stderr = as_bytes(error.stderr)
            output = stdout + (b"\n[stderr]\n" + stderr if stderr else b"")
            timed_out = True
        except OSError as error:
            os_error = str(error)
            output = os_error.encode("utf-8")
        digest = hashlib.sha256(
            (snapshot + "\0" + command).encode("utf-8")
        ).hexdigest()[:16]
        relative_path = Path("gate") / f"test-{digest}.log"
        _atomic_write_bytes(self.run_dir / relative_path, output)
        test = {
            "command": command,
            "status": "missing",
            "exit_code": exit_code,
            "evidence_path": relative_path.as_posix(),
            "output_sha256": hashlib.sha256(output).hexdigest(),
        }
        reason = None
        if timed_out:
            test["status"] = "timeout"
            reason = "complete test command timed out"
        elif os_error is not None:
            reason = f"complete test command unavailable: {os_error}"
        elif exit_code in (127, 9009):
            reason = f"complete test command unavailable (exit {exit_code})"
        elif exit_code == 0:
            test["status"] = "passed"
        else:
            test["status"] = "failed"
            reason = f"complete test command failed with exit code {exit_code}"
        return test, reason

    @_transactional
    def record_gate(self, snapshot, timeout=300):
        """Run the complete preflight test command and finalize the gate."""
        if not snapshot:
            raise ValueError("final snapshot is required")
        if not self._code_changed():
            raise ValueError("Integration Gate requires changed code")
        current = self._data.get("current_snapshot", self._data["original_snapshot"])
        if snapshot != current:
            raise ValueError(
                "gate snapshot must match the latest recorded code snapshot"
            )
        repository = self._data.get("repository")
        if not repository or not Path(repository).is_dir():
            raise ValueError("repository path is unavailable for the gate snapshot")
        _verify_git_tree(repository, snapshot, "gate snapshot")
        reasons = []
        worktree_snapshot, worktree_error = _worktree_snapshot(repository)
        if worktree_error:
            reasons.append(worktree_error)
        elif worktree_snapshot != snapshot:
            reasons.append(
                "gate snapshot does not match the current working tree: "
                f"recorded {snapshot}, working tree {worktree_snapshot}; "
                "unrecorded code changes require a new snapshot and resolution"
            )
        base = self._data["original_base"]
        active_findings = {
            finding["id"]: finding for finding in self._data["findings"]
            if finding.get("merged_into") is None
        }
        accepted_ids = sorted({
            ruling["finding_id"] for ruling in self._data["rulings"]
            if ruling["verdict"] == "accepted"
            and ruling["finding_id"] in active_findings
        })
        changed_paths, diff_error = self._cumulative_changed_paths(snapshot)
        if diff_error:
            reasons.append(diff_error)
            changed_paths = []
        else:
            authorized_paths = set()
            for authorization in self._data["authorizations"]:
                if any(
                    finding_id in accepted_ids
                    for finding_id in authorization["finding_ids"]
                ):
                    authorized_paths.update(authorization["paths"])
            try:
                authorized_paths.update(_git_changed_paths(
                    repository,
                    self._data["original_base"],
                    self._data["original_snapshot"],
                ))
            except (OSError, ValueError) as error:
                reasons.append(f"cannot compute original review diff: {error}")
            unauthorized = [
                path for path in changed_paths if path not in authorized_paths
            ]
            if unauthorized:
                raise ValueError(
                    "cumulative changed paths outside authorized paths require "
                    f"reauthorization: {', '.join(unauthorized)}"
                )
        matching = [
            report for report in self._data["reports"]
            if report.get("phase") == "gate" and report.get("snapshot") == snapshot
        ]
        reviewer = {
            "name": None,
            "pair": "Skeptic@Correctness",
            "freshness": None,
            "report_id": None,
            "report_ids": [report["id"] for report in matching],
            "reporters": [{
                "report_id": report["id"],
                "reviewer": report.get("reviewer"),
                "freshness": report.get("freshness"),
                "status": report.get("status"),
            } for report in matching],
            "status": "missing",
        }
        confirmed_regressions = []
        if not matching:
            reasons.append(
                f"no Integration Gate reviewer report for snapshot {snapshot}"
            )
        else:
            reviewer["name"] = matching[0].get("reviewer")
            if len({report.get("reviewer") for report in matching}) > 1:
                reviewer["name"] = ", ".join(sorted({
                    str(report.get("reviewer")) for report in matching
                }))
            freshness_values = {report.get("freshness") for report in matching}
            reviewer["freshness"] = matching[0].get("freshness")
            if len(freshness_values) > 1:
                reviewer["freshness"] = (
                    "REUSED" if "REUSED" in freshness_values else "FRESH"
                )
            if len(matching) == 1:
                reviewer["report_id"] = matching[0]["id"]
            report_statuses = set()
            complete_reports = []
            for report in matching:
                if report.get("status") != "complete":
                    report_statuses.add("incomplete")
                    reasons.append(
                        "gate reviewer report incomplete: "
                        f"{report.get('incomplete_reason', 'unknown')} "
                        f"({report.get('error', '')})"
                    )
                elif (
                    report.get("axis") != "correctness"
                    or report.get("lens") != "skeptic"
                ):
                    report_statuses.add("invalid")
                    reasons.append("gate reviewer must be Skeptic@Correctness")
                else:
                    report_statuses.add("complete")
                    complete_reports.append(report)
            if "incomplete" in report_statuses:
                reviewer["status"] = "incomplete"
            elif "invalid" in report_statuses:
                reviewer["status"] = "invalid"
            else:
                reviewer["status"] = "complete"
            all_observations = {
                item["id"]: item for item in self._data["observations"]
            }
            findings_by_observation = {}
            for finding in self._data["findings"]:
                for observation_id in finding["observation_ids"]:
                    findings_by_observation[observation_id] = finding
            rulings = {
                (item["finding_id"], item["axis"]): item
                for item in self._data["rulings"]
            }
            for report in complete_reports:
                for observation_id in report.get("observation_ids", []):
                    observation = all_observations.get(observation_id)
                    if (
                        observation is None
                        or observation.get("validity") != "valid"
                        or observation.get("report_id") != report["id"]
                    ):
                        reasons.append(
                            f"gate observation {observation_id} is missing or invalid"
                        )
                        continue
                    finding = findings_by_observation.get(observation_id)
                    if finding is None:
                        reasons.append(
                            f"gate observation {observation_id} is not associated "
                            "with a Finding"
                        )
                        continue
                    ruling = rulings.get((finding["id"], observation["axis"]))
                    if ruling is None:
                        reasons.append(
                            f"gate finding {finding['id']} has no "
                            f"{observation['axis']} ruling"
                        )
                        continue
                    if ruling["verdict"] == "accepted":
                        confirmed_regressions.append(finding["id"])
            confirmed_regressions = sorted(set(confirmed_regressions))
            for finding_id in confirmed_regressions:
                reasons.append(
                    f"confirmed regression in gate finding {finding_id}"
                )

        command = self._data.get("preflight_test_command")
        if not command:
            test = {
                "command": None,
                "status": "missing",
                "exit_code": None,
                "evidence_path": None,
                "output_sha256": None,
            }
            reasons.append(
                "no preflight-verified complete project test command recorded"
            )
        else:
            test, test_reason = self._run_gate_tests(command, snapshot, timeout)
            if test_reason:
                reasons.append(test_reason)

        resolution_map = {
            item["finding_id"]: item for item in self._data["resolutions"]
        }
        resolutions = []
        for finding_id in accepted_ids:
            resolution = resolution_map.get(finding_id)
            if resolution is None:
                resolution_status = "MISSING"
                reasons.append(
                    f"accepted finding {finding_id} has no recorded Resolution"
                )
            else:
                resolution_status = resolution["status"]
            resolutions.append({
                "finding_id": finding_id,
                "status": resolution_status,
            })

        if test.get("status") == "failed" or confirmed_regressions:
            status = "FAIL"
        elif reasons:
            status = "INCOMPLETE"
        else:
            status = "PASS"
        result = {
            "status": status,
            "snapshot": snapshot,
            "base": base,
            "diff_command": f"git diff {base} {snapshot}",
            "changed_paths": changed_paths,
            "test": test,
            "reviewer": reviewer,
            "resolutions": resolutions,
            "confirmed_regressions": confirmed_regressions,
            "reasons": reasons,
        }
        self._data["gate_result"] = result
        self._save()
        return deepcopy(result)

    def _revalidate_gate_worktree(self):
        gate = self._data.get("gate_result") or {}
        if gate.get("status") not in _GATE_RECORDED:
            return
        repository = self._data.get("repository")
        if not repository or not Path(repository).is_dir():
            self._invalidate_gate_locked(
                "repository path is unavailable to verify Integration Gate snapshot",
                None,
            )
            self._save()
            return
        actual, error = _worktree_snapshot(repository)
        if error:
            self._invalidate_gate_locked(
                "cannot verify working tree against Integration Gate snapshot: "
                + error,
                None,
            )
            self._save()
            return
        if actual != gate.get("snapshot"):
            self._invalidate_gate_locked(
                "working tree changed after Integration Gate", actual,
            )
            self._save()

    def export_json(self):
        """Return the stable machine-readable state used by later evaluation."""
        self._revalidate_gate_worktree()
        return _json_bytes(self._data).decode("utf-8")

    def export_markdown(self):
        """Return an axis-first report without changing reviewer Markdown."""
        self._revalidate_gate_worktree()
        observations = {item["id"]: item for item in self._data["observations"]}
        rulings = {
            (item["finding_id"], item["axis"]): item for item in self._data["rulings"]
        }
        resolutions = {item["finding_id"]: item for item in self._data["resolutions"]}
        merged_ids = {
            item["id"] for item in self._data["findings"] if item["merged_into"] is not None
        }
        accepted_ids = {
            item["finding_id"] for item in self._data["rulings"]
            if item["verdict"] == "accepted" and item["finding_id"] not in merged_ids
        }
        deferred_ids = {
            item["finding_id"] for item in self._data["rulings"]
            if item["verdict"] == "deferred" and item["finding_id"] not in merged_ids
        }
        round_reports = [
            item for item in self._data["reports"]
            if item.get("phase", "round") == "round"
        ]
        incomplete_count = sum(
            item["status"] == "incomplete" for item in round_reports
        )
        lines = [
            "# Cross-review report",
            "",
            f"Run: {self._data['run_id']}",
            f"Original base: {self._data['original_base']}",
            f"Original snapshot: {self._data['original_snapshot']}",
            f"Accepted findings: {len(accepted_ids)}",
            f"Deferred findings: {len(deferred_ids)}",
            f"Incomplete reports: {incomplete_count}",
            "",
        ]
        identity = self._data.get("model_identity")
        if identity:
            lines.extend([
                f"Model declaration: {identity['declaration']}",
                identity.get("reviewer_families_line", "REVIEWER FAMILIES: 0"),
                "",
            ])
            for participant in self._data.get("model_records", []):
                requested = participant.get("requested") or {}
                actual = participant.get("actual") or {}
                requested_label = (
                    f"{requested.get('provider')}/{requested.get('model')}"
                    if requested.get("provider") and requested.get("model")
                    else "UNKNOWN"
                )
                actual_label = (
                    f"{actual.get('provider')}/{actual.get('model')}"
                    if actual.get("provider") and actual.get("model")
                    else "UNKNOWN"
                )
                pair = f", {participant['pair']}" if participant.get("pair") else ""
                lines.append(
                    f"- {participant['name']} ({participant['role']}, "
                    f"{participant.get('transport', 'unknown')}{pair}): "
                    f"requested {requested_label}; actual {actual_label}; "
                    f"family {participant.get('family') or 'UNKNOWN'}"
                )
            lines.append("")
        associated = {
            observation_id
            for finding in self._data["findings"]
            for observation_id in finding["observation_ids"]
        }
        for axis, label in _EXPORT_AXES:
            lines.extend([f"## {label}", ""])
            axis_rulings = [item for item in self._data["rulings"] if item["axis"] == axis]
            incomplete_reports = [
                item for item in round_reports
                if item["axis"] == axis and item["status"] == "incomplete"
            ]
            if any(item["verdict"] == "accepted" for item in axis_rulings):
                verdict = "FAIL"
            elif incomplete_reports:
                verdict = "INCOMPLETE"
            elif any(item["verdict"] == "deferred" for item in axis_rulings):
                verdict = "DEFERRED"
            elif axis_rulings:
                verdict = "PASS"
            else:
                verdict = "NOT RULED"
            lines.extend([f"Axis verdict: {verdict}", ""])
            for report in incomplete_reports:
                lines.extend([
                    f"Coverage: INCOMPLETE — {report['reviewer']}: "
                    f"{report['incomplete_reason']} ({report['error']})",
                    "",
                ])
            for finding in self._data["findings"]:
                axis_observations = [
                    observations[item] for item in finding["observation_ids"]
                    if observations[item]["axis"] == axis
                ]
                if not axis_observations:
                    continue
                lines.extend([
                    f"### {finding['id']} — {axis_observations[0]['title']}",
                    "",
                ])
                ruling = rulings.get((finding["id"], axis))
                if ruling:
                    lines.append(f"Ruling: {ruling['verdict'].upper()} — {ruling['reason']}")
                else:
                    lines.append("Ruling: NOT RULED")
                resolution = resolutions.get(finding["id"])
                if resolution:
                    lines.append(
                        f"Resolution: {resolution['status']} — {resolution['evidence']} "
                        f"(snapshot: {resolution['snapshot']})"
                    )
                elif ruling and ruling["verdict"] == "accepted":
                    lines.append("Resolution: OPEN — awaiting an authorized fix")
                lines.extend(["", "Observations:", ""])
                for observation in axis_observations:
                    phase_label = (
                        "gate" if observation.get("phase") == "gate"
                        else f"round {observation['round']}"
                    )
                    if observation.get("kind") == "prior_finding_claim":
                        lines.append(
                            f"- {observation['id']} — {observation['reviewer']}, "
                            f"{phase_label}, {observation['lens']}, prior-finding "
                            f"claim {observation.get('claim_text') or observation.get('claim_status')} "
                            f"for {observation['finding_id']}: {observation['title']}"
                        )
                    else:
                        location = observation["location"]
                        lines.append(
                            f"- {observation['id']} — {observation['reviewer']}, "
                            f"{phase_label}, {observation['lens']}, "
                            f"{observation['severity']}, {location['path']}:{location['line']}"
                        )
                    for evidence_line in observation["evidence"].splitlines():
                        lines.append(f"  {evidence_line}")
                lines.append("")
            unassociated = [
                item for item in self._data["observations"]
                if item["validity"] == "valid"
                and item["axis"] == axis and item["id"] not in associated
            ]
            if unassociated:
                lines.extend(["### Unassociated observations", ""])
                for observation in unassociated:
                    lines.append(f"- {observation['id']} — {observation['title']}")
                lines.append("")
        lines.extend(self._gate_markdown_lines())
        lines.append("")
        if self._data["mode"] == "review-fix" and self._data["authorizations"]:
            fixed_count = sum(
                finding_id in accepted_ids
                and resolutions.get(finding_id, {}).get("status") == "FIXED"
                for finding_id in accepted_ids
            )
            lines.append(f"FIX LOOP COMPLETE — {fixed_count} of {len(accepted_ids)} fixed")
        else:
            lines.append("REVIEW COMPLETE")
        return "\n".join(lines).rstrip() + "\n"

    def _gate_markdown_lines(self):
        gate = self._data.get("gate_result") or {"status": "NOT RUN"}
        status = gate.get("status", "NOT RUN")
        if status == "NOT RUN":
            line = "Integration Gate: NOT RUN"
            invalidated = gate.get("invalidated")
            if invalidated:
                line += (
                    f" — invalidated ({invalidated.get('reason', 'later code change')}; "
                    f"previous {invalidated.get('previous_status')})"
                )
            return [line]
        lines = [f"Integration Gate: {status}"]
        reviewer = gate.get("reviewer") or {}
        if reviewer.get("freshness"):
            lines.append(f"FRESHNESS: {reviewer['freshness']}")
        if reviewer.get("name"):
            lines.append(
                f"Gate reviewer: {reviewer['name']} "
                f"({reviewer.get('pair', 'Skeptic@Correctness')})"
            )
        if gate.get("diff_command"):
            paths = len(gate.get("changed_paths", []))
            lines.append(
                f"Gate diff: {gate['diff_command']} ({paths} changed path(s))"
            )
        test = gate.get("test") or {}
        if test.get("command"):
            lines.append(
                f"Gate test: {test['command']} — {test.get('status', 'missing')} "
                f"(exit {test.get('exit_code')})"
            )
        else:
            lines.append(f"Gate test: {test.get('status', 'missing')}")
        resolutions = gate.get("resolutions") or []
        if resolutions:
            summary = ", ".join(
                f"{item['finding_id']}={item['status']}" for item in resolutions
            )
            lines.append(f"Gate resolutions: {summary}")
        for reason in gate.get("reasons", []):
            lines.append(f"Gate reason: {reason}")
        return lines

    @classmethod
    def load(cls, run_dir):
        run_dir = Path(run_dir)
        with (run_dir / "run.json").open(encoding="utf-8") as handle:
            data = json.load(handle)
        if data.get("schema_version") != SCHEMA_VERSION:
            raise ValueError("unsupported run.json schema version")
        return cls(run_dir, data)


def _parser():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    initialize = commands.add_parser("init", help="initialize a unique run directory")
    initialize.add_argument("--repo", default=".")
    initialize.add_argument("--base", required=True)
    initialize.add_argument("--snapshot", required=True)
    initialize.add_argument("--run-id")
    initialize.add_argument(
        "--required-axis", action="append", choices=sorted(shared.REVIEW_AXES),
        help="required evaluation axis; repeatable (default: correctness)",
    )
    initialize.add_argument(
        "--required-axes", nargs="+", choices=sorted(shared.REVIEW_AXES),
        help="required evaluation axes",
    )
    initialize.add_argument(
        "--fix", action="store_true",
        help="allow an interactive post-report selection; does not authorize changes",
    )

    def run_command(name, help_text):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--run-dir", required=True)
        return command

    import_report = run_command("import-report", "import reviewer Markdown bytes")
    import_report.add_argument("--reviewer", required=True)
    import_report.add_argument("--round", type=int, required=True)
    import_report.add_argument("--report", required=True, help="file path, or - for stdin")

    incomplete = run_command("incomplete", "record missing, malformed, or timed-out evidence")
    incomplete.add_argument("--reviewer", required=True)
    incomplete.add_argument("--round", type=int, required=True)
    incomplete.add_argument("--axis", choices=sorted(_AXES), required=True)
    incomplete.add_argument("--lens", choices=sorted(_LENSES), required=True)
    incomplete.add_argument("--kind", choices=("missing", "malformed", "timeout"), required=True)
    incomplete.add_argument("--reason", required=True)
    incomplete.add_argument("--report", help="optional raw output file, or - for stdin")

    create = run_command("create-finding", "create a controller-owned Finding")
    create.add_argument("--observation", nargs="+", required=True)

    associate = run_command("associate", "associate Observations with a Finding")
    associate.add_argument("--finding", required=True)
    associate.add_argument("--observation", nargs="+", required=True)

    merge = run_command("merge", "merge Findings by Observation re-association")
    merge.add_argument("--target", required=True)
    merge.add_argument("--source", nargs="+", required=True)
    merge.add_argument("--reason", required=True)

    split = run_command("split", "split Observations into a fresh Finding")
    split.add_argument("--source", required=True)
    split.add_argument("--observation", nargs="+", required=True)
    split.add_argument("--reason", required=True)

    ruling = run_command("rule", "record a per-axis controller Ruling")
    ruling.add_argument("--finding", required=True)
    ruling.add_argument("--axis", choices=sorted(shared.REVIEW_AXES), required=True)
    ruling.add_argument("--verdict", choices=sorted(_VERDICTS), required=True)
    ruling.add_argument("--reason", required=True)

    authorization = run_command("authorize", "record a scoped Fix Authorization")
    authorization.add_argument("--finding", nargs="+", required=True)
    authorization.add_argument("--path", nargs="+", required=True)
    authorization.add_argument("--intent", required=True)

    resolution = run_command("resolve", "record a controller-confirmed Resolution")
    resolution.add_argument("--finding", required=True)
    resolution.add_argument("--status", choices=sorted(_RESOLUTIONS), required=True)
    resolution.add_argument("--evidence", required=True)
    resolution.add_argument("--snapshot", required=True)
    resolution.add_argument("--authorization", help="Fix Authorization ID for a non-OPEN resolution")
    resolution.add_argument("--changed-path", nargs="+", default=[])

    preflight = run_command("preflight", "record the complete preflight-verified test command")
    preflight.add_argument("--test-command", required=True)

    model_identity = run_command(
        "record-model-identity", "record a model_identity.py result",
    )
    model_identity.add_argument(
        "--result", required=True, help="model identity result JSON file, or - for stdin",
    )

    gate_report = run_command("import-gate-report", "import the single Integration Gate reviewer report")
    gate_report.add_argument("--reviewer", required=True)
    gate_report.add_argument("--snapshot", required=True)
    gate_report.add_argument("--freshness", choices=("FRESH", "REUSED"), required=True)
    gate_report.add_argument("--report", required=True, help="file path, or - for stdin")

    gate_incomplete = run_command("gate-incomplete", "record missing or timed-out gate reviewer evidence")
    gate_incomplete.add_argument("--reviewer", required=True)
    gate_incomplete.add_argument("--snapshot", required=True)
    gate_incomplete.add_argument("--freshness", choices=("FRESH", "REUSED"), required=True)
    gate_incomplete.add_argument("--kind", choices=("missing", "malformed", "timeout"), required=True)
    gate_incomplete.add_argument("--reason", required=True)

    gate = run_command("gate", "run the complete test command and finalize the Integration Gate")
    gate.add_argument("--snapshot", required=True)
    gate.add_argument("--test-timeout", type=float, default=300.0)

    export = run_command("export", "export stable JSON or axis-first Markdown")
    export.add_argument("--format", choices=("json", "markdown"), required=True)
    export.add_argument("--output", default="-", help="output path, or - for stdout")
    return parser


def _read_raw(path):
    if path == "-":
        return sys.stdin.buffer.read()
    return Path(path).read_bytes()


def _write_stdout_utf8(text):
    stream = getattr(sys.stdout, "buffer", None)
    if stream is not None:
        stream.write(text.encode("utf-8"))
        stream.flush()
    else:
        sys.stdout.write(text)
        sys.stdout.flush()


def _print_json(value):
    _write_stdout_utf8(_json_bytes(value).decode("utf-8"))


def main(argv=None):
    args = _parser().parse_args(argv)
    if args.command == "init":
        required_axes = None
        if args.required_axes or args.required_axis:
            required_axes = list(args.required_axes or []) + list(args.required_axis or [])
        state = RunState.initialize(
            args.repo, args.base, args.snapshot, args.run_id, fix=args.fix,
            required_axes=required_axes,
        )
        _write_stdout_utf8(f"{state.run_dir}\n")
        return 0

    state = RunState.load(args.run_dir)
    if args.command == "import-report":
        result = state.import_report(args.reviewer, args.round, _read_raw(args.report))
    elif args.command == "incomplete":
        raw = _read_raw(args.report) if args.report else None
        result = state.record_incomplete(
            args.reviewer, args.round, args.axis, args.lens,
            args.kind, args.reason, raw=raw,
        )
    elif args.command == "create-finding":
        result = state.create_finding(args.observation)
    elif args.command == "associate":
        result = state.associate(args.finding, args.observation)
    elif args.command == "merge":
        result = state.merge_findings(args.target, args.source, args.reason)
    elif args.command == "split":
        result = state.split_finding(args.source, args.observation, args.reason)
    elif args.command == "rule":
        result = state.record_ruling(args.finding, args.axis, args.verdict, args.reason)
    elif args.command == "authorize":
        result = state.record_authorization(args.finding, args.path, args.intent)
    elif args.command == "resolve":
        result = state.record_resolution(
            args.finding, args.status, args.evidence, args.snapshot,
            authorization_id=args.authorization, changed_paths=args.changed_path,
        )
    elif args.command == "preflight":
        result = state.record_preflight_test_command(args.test_command)
    elif args.command == "record-model-identity":
        result = state.record_model_identity(
            json.loads(_read_raw(args.result).decode("utf-8"))
        )
    elif args.command == "import-gate-report":
        result = state.import_gate_report(
            args.reviewer, args.snapshot, args.freshness, _read_raw(args.report),
        )
    elif args.command == "gate-incomplete":
        result = state.record_gate_incomplete(
            args.reviewer, args.snapshot, args.freshness, args.kind, args.reason,
        )
    elif args.command == "gate":
        result = state.record_gate(args.snapshot, timeout=args.test_timeout)
    elif args.command == "export":
        content = state.export_json() if args.format == "json" else state.export_markdown()
        if args.output == "-":
            _write_stdout_utf8(content)
        else:
            _atomic_write_bytes(args.output, content.encode("utf-8"))
        return 0
    else:
        raise ValueError(f"unknown command: {args.command}")
    _print_json(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
