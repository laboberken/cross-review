"""Small shared primitives for cross-review command-line helpers."""

import os
from pathlib import Path
import tempfile


REVIEW_AXES = frozenset({"correctness", "spec", "standards"})
AXES = REVIEW_AXES | {"undeclared"}
AXIS_LABELS = (
    ("correctness", "Correctness"),
    ("spec", "Spec"),
    ("standards", "Standards"),
)
EXPORT_AXES = AXIS_LABELS + (("undeclared", "Undeclared"),)


def atomic_write_bytes(path, content, replace=os.replace):
    """Replace *path* atomically, leaving the old file intact on failure."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp",
    )
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise
