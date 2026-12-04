"""Paths held inside a root."""

from __future__ import annotations

from pathlib import Path

from any_file._errors import PathEscapeError


def resolve_within(root: Path, ref: str | Path) -> Path:
    """``ref`` resolved under ``root``, refused with :class:`PathEscapeError` when it lands outside.

    ``ref`` may be relative (joined onto ``root``) or absolute; either way the fully
    resolved result must be inside the resolved ``root``.
    """
    root_resolved = root.resolve()
    candidate = Path(ref)
    resolved = (candidate if candidate.is_absolute() else root_resolved / candidate).resolve()
    if not resolved.is_relative_to(root_resolved):
        msg = f"{str(ref)!r} escapes {root_resolved}"
        raise PathEscapeError(msg, str(ref))
    return resolved
