"""``session.json``: the supervisor's account of the session, rewritten atomically on every change and read by every verb."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, replace
from typing import TYPE_CHECKING

from atomic_io import atomic_write_json

if TYPE_CHECKING:
    from any_dev.layout import Layout

UP, STARTING, FAILED, STOPPED = "up", "starting", "failed", "stopped"


@dataclass(frozen=True)
class Row:
    """One service as the supervisor last saw it. ``state`` is an ``any_proc`` state name; ``pid`` and ``start`` name the process."""

    name: str
    ready: str | None
    primary: bool
    log: str
    url: str | None
    state: str
    pid: int | None
    start: str | None
    reason: str | None


@dataclass(frozen=True)
class Record:
    """The session. ``state`` is starting, up, failed or stopped; ``reason`` says why for the last two (a breach, idle, a failure)."""

    session: str
    repo: str
    worktree: str
    supervisor_pid: int
    supervisor_start: str
    started: float
    max_idle: float
    state: str
    reason: str | None
    failed: str | None
    services: tuple[Row, ...]

    def with_state(self, state: str, reason: str | None = None, failed: str | None = None) -> Record:
        return replace(self, state=state, reason=reason, failed=failed)


def write_record(layout: Layout, record: Record) -> None:
    """Replace ``session.json`` whole; a reader never sees half of it. Not synced to disk: the record is rebuilt by the next session."""
    atomic_write_json(layout.record, asdict(record), indent=1, fsync=False)


def read_record(layout: Layout) -> Record | None:
    """The record, or None when there is none or it does not parse (a session from another version)."""
    try:
        raw = json.loads(layout.record.read_text(encoding="utf-8"))
        rows = tuple(Row(**row) for row in raw.pop("services"))
        return Record(**raw, services=rows)
    except (FileNotFoundError, json.JSONDecodeError, TypeError, KeyError):
        return None
