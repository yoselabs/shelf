from __future__ import annotations

from typing import TYPE_CHECKING

from stream_proc import proctable

if TYPE_CHECKING:
    from collections.abc import Callable

    from stream_proc.procfs import Proc

CPU_PROGRESS_S = 1.0


class Stall:
    def __init__(self, pid: int, now: float, *, table: Callable[[], dict[int, Proc]] = proctable.table) -> None:
        self._pid = pid
        self._active = now
        self._previous: dict[tuple[int, str], float] = {}
        self._grown = 0.0
        self._table = table
        self._next = now

    def sampled(self, *, now: float, last_output: float, seconds: float) -> bool:
        if now < self._next:
            return False
        self._next = now + 2.0
        return self.expired(now=now, last_output=last_output, seconds=seconds)

    def expired(self, *, now: float, last_output: float, seconds: float) -> bool:
        rows = self._table()
        own = rows.get(self._pid)
        if own is None:
            self._previous = {}
            self._active = now
            return False
        tree = [own, *proctable.descendants(self._pid, rows)]
        current = {(row.pid, row.start): row.cpu_s for row in tree}
        self._grown += sum(max(0.0, cpu - self._previous.get(key, cpu)) for key, cpu in current.items())
        if current.keys() - self._previous.keys() or self._grown >= CPU_PROGRESS_S:
            self._active = now
            self._grown = 0.0
        self._previous = current
        return now - max(self._active, last_output) >= seconds
