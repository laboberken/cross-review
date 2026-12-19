"""Materialize one allowed evaluation change in a physically isolated git repo."""

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from corpus import load_case


@dataclass
class MaterializedCase:
    path: Path
    base_commit: str
    snapshot: str
    case: dict

    @property
    def changed_snapshot(self):
        return self.snapshot


def _git(repo, *arguments):
    return subprocess.run(
        ("git", "-C", str(repo), *arguments),
        check=True, capture_output=True, text=True,
    ).stdout.strip()


def _copy_file(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)


def _copy_allowed(source, allowed, destination):
    for relative in allowed:
        source_path = source / relative
        if not source_path.exists():
            continue
        if source_path.is_symlink() or not source_path.is_file():
            raise ValueError(f"allowed input must be a regular non-symlink file: {source_path}")
        _copy_file(source_path, destination / relative)


def _changed_tree(case_dir, case, destination):
    """Populate *destination* with the allowlisted base plus changed inputs."""
    allowed = case["allowed_inputs"]
    _copy_allowed(case_dir, allowed, destination)
    _copy_allowed(case_dir / "base", allowed, destination)
    for relative in allowed:
        changed = case_dir / "changed" / relative
        current = destination / relative
        if changed.exists():
            _copy_file(changed, current)
        elif (case_dir / relative).exists():
            _copy_file(case_dir / relative, current)
        elif current.exists():
            current.unlink()


def _snapshot_worktree(repository):
    """Write the working tree as a tree object through a throwaway index."""
    descriptor, temporary = tempfile.mkstemp(prefix="cr-eval-index-")
    os.close(descriptor)
    index_path = Path(temporary)
    try:
        env = os.environ.copy()
        env["GIT_INDEX_FILE"] = str(index_path)
        subprocess.run(
            ("git", "-C", str(repository), "read-tree", "HEAD"),
            check=True, capture_output=True, text=True, env=env,
        )
        subprocess.run(
            ("git", "-C", str(repository), "add", "-A"),
            check=True, capture_output=True, text=True, env=env,
        )
        return subprocess.run(
            ("git", "-C", str(repository), "write-tree"),
            check=True, capture_output=True, text=True, env=env,
        ).stdout.strip()
    finally:
        index_path.unlink(missing_ok=True)


def materialize_case(case_dir, destination):
    """Copy only allowlisted base/changed files into a new temporary git repo.

    The oracle, validation code, expected fixes, sibling cases, and evaluation
    implementation stay outside *destination*. The base is committed and the
    changed allowlisted tree is captured as a separate tree snapshot so
    reviewers inspect the two-object ``git diff <BASE> <SNAP>``.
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
        if changed.exists():
            _copy_file(changed, current)
        elif (case_dir / relative).exists():
            _copy_file(case_dir / relative, current)
        elif current.exists():
            current.unlink()

    snapshot = _snapshot_worktree(destination)
    return MaterializedCase(
        path=destination, base_commit=base_commit, snapshot=snapshot, case=case,
    )


def run_validation(case_dir, timeout=20):
    """Run a case's hidden validation on the evaluation side, outside scratch."""
    case_dir = Path(case_dir).resolve()
    case = load_case(case_dir)
    validation_script = case_dir / "validate.py"
    if not validation_script.is_file():
        raise ValueError(f"case has no validation script: {case['id']}")
    with tempfile.TemporaryDirectory(prefix="cr-hidden-validation-") as temporary:
        validation_root = Path(temporary)
        _changed_tree(case_dir, case, validation_root)
        _copy_file(validation_script, validation_root / "validate.py")
        return subprocess.run(
            case["validation"], cwd=validation_root, capture_output=True,
            text=True, timeout=timeout,
        )


validate_case = run_validation
