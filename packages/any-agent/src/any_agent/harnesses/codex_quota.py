"""Discover the newest Codex quota evidence across native rollout dates."""

from __future__ import annotations

from typing import TYPE_CHECKING

from any_agent.quota import QuotaReading, quota_windows

if TYPE_CHECKING:
    from pathlib import Path


def read(root: Path, days: int) -> tuple[QuotaReading, ...]:
    """Newest quota report in the last populated dates, skipping unreadable rollouts."""
    if isinstance(days, bool) or days < 1:
        msg = "days must be a positive integer"
        raise ValueError(msg)
    files: list[tuple[float, Path]] = []
    for day in sorted(path for path in root.glob("*/*/*") if path.is_dir())[-days:]:
        for path in sorted(day.glob("rollout-*.jsonl")):
            try:
                files.append((path.stat().st_mtime, path))
            except OSError:  # lossy-ok: a vanished/unreadable rollout must not hide other quota evidence
                continue
    newest: QuotaReading | None = None
    newest_path = root
    for mtime, path in sorted(files, key=lambda file: file[0], reverse=True):
        # A report cannot postdate its file; equality can still change the original path-order tie winner.
        if newest is not None and mtime < newest.at:
            break
        try:
            reading = max(quota_windows(path), key=lambda reading: reading.at, default=None)
        except OSError:  # lossy-ok: discovery skips unreadable files; the explicit file reader still raises
            continue
        if reading is not None and (newest is None or reading.at > newest.at or (reading.at == newest.at and path < newest_path)):
            newest, newest_path = reading, path
    return (newest,) if newest is not None else ()
