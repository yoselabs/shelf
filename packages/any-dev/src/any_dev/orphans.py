"""Services left behind by a supervisor that is gone: stopped by pid and start token, never by name."""

from __future__ import annotations

from typing import TYPE_CHECKING

from stream_proc import stop_pid

if TYPE_CHECKING:
    from any_dev.record import Record


def reap_orphans(record: Record | None) -> tuple[int, ...]:
    """Stop each service of ``record`` that still runs as recorded (same pid and start token); returns the pids that survived.

    A pid that is gone, or now belongs to another process (its start token differs), is not signalled. A row with no start
    token is never stopped: without it the pid proves nothing. Call it only when no supervisor holds the session lock.
    """
    if record is None:
        return ()
    survivors: list[int] = []
    for row in record.services:
        if row.pid is not None and row.start is not None:
            survivors.extend(stop_pid(row.pid, row.start))
    return tuple(survivors)
