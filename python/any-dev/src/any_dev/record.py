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
    atomic_write_json(layout.record, asdict(record), indent=1, fsync=False)


def read_record(layout: Layout) -> Record | None:
    try:
        raw = json.loads(layout.record.read_text(encoding="utf-8"))
        rows = tuple(Row(**row) for row in raw.pop("services"))
        return Record(**raw, services=rows)
    except (FileNotFoundError, json.JSONDecodeError, TypeError, KeyError):
        return None
