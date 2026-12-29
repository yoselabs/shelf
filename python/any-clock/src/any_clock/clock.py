from __future__ import annotations

import math
import threading
from contextlib import contextmanager
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterable, Mapping


class PhaseClock:
    def __init__(
        self,
        now: Callable[[], float],
        limits: Mapping[str, float] | None = None,
        *,
        root: str = "run",
        exempt: Iterable[str] = (),
        budget: float | None = None,
        elapsed: float = 0.0,
    ) -> None:
        self._now = now
        self._limits = dict(limits or {})
        self._exempt = frozenset(exempt)
        self._budget = budget
        if not (math.isfinite(elapsed) and elapsed >= 0):
            msg = f"elapsed must be a non-negative number of seconds, got {elapsed!r}"
            raise ValueError(msg)
        self._lock = threading.Lock()
        start = self._last = now()
        self._t0 = start - elapsed
        self._stack = [root]
        self._totals = {root: elapsed}

    @property
    def started(self) -> float:
        return self._t0

    def _book(self) -> float:
        t = max(self._now(), self._last)
        self._totals[self._stack[-1]] += t - self._last
        self._last = t
        return t

    @contextmanager
    def phase(self, name: str) -> Generator[None]:
        with self._lock:
            self._book()
            self._stack.append(name)
            self._totals.setdefault(name, 0.0)
        try:
            yield
        finally:
            with self._lock:
                try:
                    self._book()
                finally:
                    self._stack.pop()

    def book(self, phase: str, seconds: float) -> float:
        with self._lock:
            self._book()
            donor = self._stack[-1]
            if phase == donor or not seconds > 0:
                return 0.0
            moved = min(seconds, self._totals[donor])
            self._totals[donor] -= moved
            self._totals[phase] = self._totals.get(phase, 0.0) + moved
            return moved

    def current(self) -> str:
        with self._lock:
            return self._stack[-1]

    def wall(self) -> float:
        with self._lock:
            return self._book() - self._t0

    def total(self, name: str) -> float:
        with self._lock:
            self._book()
            return self._totals.get(name, 0.0)

    def totals(self) -> dict[str, float]:
        with self._lock:
            self._book()
            return dict(self._totals)

    def charged(self) -> float:
        return sum(s for name, s in self.totals().items() if name not in self._exempt)

    def over(self) -> list[tuple[str, float, float]]:
        totals = self.totals()
        found = [(name, totals.get(name, 0.0), cap) for name, cap in self._limits.items() if totals.get(name, 0.0) > cap]
        spent = sum(s for name, s in totals.items() if name not in self._exempt)
        if self._budget is not None and spent > self._budget:
            found.append(("charged", spent, self._budget))
        return found
