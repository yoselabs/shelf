from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

    from any_clock._types import Clock


class Direction(StrEnum):
    FORWARD = "forward"
    BACKWARD = "backward"


@dataclass(frozen=True)
class Jump:
    direction: Direction
    wall_before: float
    wall_after: float
    monotonic_elapsed: float
    difference: float


class JumpWatch:
    def __init__(self, wall: Clock, monotonic: Clock, on_jump: Callable[[Jump], None], *, tolerance: float = 1.0) -> None:
        if not tolerance >= 0:
            message = f"tolerance must not be negative, got {tolerance!r}"
            raise ValueError(message)
        self._wall, self._monotonic, self._on_jump, self._tolerance = wall, monotonic, on_jump, tolerance
        self._last_wall, self._last_monotonic = wall(), monotonic()

    def sample(self) -> Jump | None:
        wall, monotonic = self._wall(), self._monotonic()
        before, elapsed = self._last_wall, monotonic - self._last_monotonic
        self._last_wall, self._last_monotonic = wall, monotonic
        difference = wall - before - elapsed
        if abs(difference) <= self._tolerance:
            return None
        jump = Jump(Direction.FORWARD if difference > 0 else Direction.BACKWARD, before, wall, elapsed, difference)
        with suppress(Exception):
            self._on_jump(jump)
        return jump
