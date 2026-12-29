from __future__ import annotations

from typing import TYPE_CHECKING

from stream_proc import stop_pid

if TYPE_CHECKING:
    from any_dev.record import Record


def reap_orphans(record: Record | None) -> tuple[int, ...]:
    if record is None:
        return ()
    survivors: list[int] = []
    for row in record.services:
        if row.pid is not None and row.start is not None:
            survivors.extend(stop_pid(row.pid, row.start))
    return tuple(survivors)
