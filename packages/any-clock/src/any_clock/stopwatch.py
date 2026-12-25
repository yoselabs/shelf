from __future__ import annotations

import math
from contextlib import suppress
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

    from any_clock._types import Clock


@dataclass(frozen=True)
class Sample:
    number: int
    elapsed: float
    command_offset: float | None
    sealed: bool


class Stopwatch:
    def __init__(self, clock: Clock, write: Callable[[Sample], None], invalidate: Callable[[], None]) -> None:
        self._clock, self._write, self._invalidate = clock, write, invalidate
        self._stopped = False
        self._origin = self._last = 0.0
        self._number = 0
        self._command: float | None = None
        try:
            self._origin = clock()
            if not math.isfinite(self._origin):
                message = "invalid monotonic origin"
                raise ValueError(message)  # noqa: TRY301
            self._save(sealed=False)
        except Exception:  # noqa: BLE001
            self._invalid()

    @property
    def running(self) -> bool:
        return not self._stopped

    def _invalid(self) -> None:
        self._stopped = True
        with suppress(Exception):
            self._invalidate()

    def _save(self, *, sealed: bool) -> None:
        sample = Sample(self._number, self._last, self._command, sealed)
        self._number += 1
        try:
            self._write(sample)
        except Exception:  # noqa: BLE001
            self._stopped = True

    def sample(self) -> None:
        self._take(command=False, seal=False)

    def mark_command(self) -> None:
        self._take(command=True, seal=False)

    def seal(self) -> None:
        self._take(command=False, seal=True)

    def _take(self, *, command: bool, seal: bool) -> None:
        if self._stopped:
            return
        try:
            elapsed = self._clock() - self._origin
            if not math.isfinite(elapsed) or elapsed < self._last:
                message = "invalid monotonic observation"
                raise ValueError(message)  # noqa: TRY301
            self._last = elapsed
            if command:
                self._command = elapsed
            self._save(sealed=seal)
            if seal:
                self._stopped = True
        except Exception:  # noqa: BLE001
            self._invalid()
