"""Materialize one allowed evaluation change in a physically isolated git repo."""

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess

from corpus import load_case


@dataclass
class MaterializedCase:
    path: Path
    base_commit: str
    case: dict


def _git(repo, *arguments):
    return subprocess.run(
        ("git", "-C", str(repo), *arguments),
        check=True, capture_output=True, text=True,
    ).stdout.strip()


def _copy_allowed(source, allowed, destination):
    for relative in allowed:
        source_path = source / relative
        if not source_path.exists():
            continue
        if source_path.is_symlink() or not source_path.is_file():
            raise ValueError(f"allowed input must be a regular non-symlink file: {source_path}")
        destination_path = destination / relative
        destination_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_path, destination_path)


def materialize_case(case_dir, destination):
    """Copy only allowlisted base/changed files into a new temporary git repo.

    The oracle, expected fixes, sibling cases, and evaluation implementation stay
    outside *destination*. The base is committed; the changed tree is left as the
    working tree so reviewers inspect ``git diff <base_commit>``.
    """
    case_dir = Path(case_dir).resolve()
    case = load_case(case_dir)
    destination = Path(destination).resolve()
    if destination == case_dir or case_dir in destination.parents:
        raise ValueError("scratch repo must be outside the source case")
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("scratch destination must be empty")
    destination.mkdir(parents=True, exist_ok=True)

    allowed = case["allowed_inputs"]
    _copy_allowed(case_dir, allowed, destination)
    _copy_allowed(case_dir / "base", allowed, destination)
    _git(destination, "init", "-q", ".")
    _git(destination, "config", "user.email", "evaluation@example.invalid")
    _git(destination, "config", "user.name", "cross-review evaluation")
    _git(destination, "add", "-A")
    _git(destination, "commit", "-q", "-m", f"base: {case['id']}")
    base_commit = _git(destination, "rev-parse", "HEAD")

    for relative in allowed:
        changed = case_dir / "changed" / relative
        current = destination / relative
        if current.exists() and not changed.exists():
            current.unlink()
    _copy_allowed(case_dir, allowed, destination)
    _copy_allowed(case_dir / "changed", allowed, destination)
    return MaterializedCase(path=destination, base_commit=base_commit, case=case)
