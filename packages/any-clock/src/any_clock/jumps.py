"""`JumpWatch`: best-effort wall-clock discontinuity evidence. Never an input to scheduling or limits."""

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
    difference: float  # wall delta minus monotonic delta, seconds; positive is a forward jump


class JumpWatch:
    """Compares wall and monotonic deltas between `sample()` calls; a drift over `tolerance` seconds calls `on_jump(Jump)`.

    Owns no thread: the host samples (before and after work, once per tick). A stable offset is reported once, at the step
    where it appeared. An error from `on_jump` is swallowed (the evidence is lost, the observed work is not affected).
    """

    def __init__(self, wall: Clock, monotonic: Clock, on_jump: Callable[[Jump], None], *, tolerance: float = 1.0) -> None:
        if not tolerance >= 0:
            message = f"tolerance must not be negative, got {tolerance!r}"
            raise ValueError(message)
        self._wall, self._monotonic, self._on_jump, self._tolerance = wall, monotonic, on_jump, tolerance
        self._last_wall, self._last_monotonic = wall(), monotonic()

    def sample(self) -> Jump | None:
        """Read both clocks; the `Jump` since the previous sample if the drift is over the tolerance (also passed to `on_jump`)."""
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
