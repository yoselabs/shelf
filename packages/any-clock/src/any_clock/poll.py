"""`Deadline` and `poll`: re-read a state until it settles, never past a deadline or a step limit."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from any_clock._types import Clock, Wait


@dataclass(frozen=True)
class Deadline:
    """A point on a monotonic (or any single) clock. `at` is a plain float, so a host may store it."""

    at: float
    clock: Clock

    @classmethod
    def after(cls, seconds: float, clock: Clock) -> Deadline:
        return cls(clock() + seconds, clock)

    def remaining(self) -> float:
        """Seconds left, never negative."""
        return max(0.0, self.at - self.clock())

    def expired(self) -> bool:
        return self.clock() >= self.at


@dataclass(frozen=True)
class Polled[T]:
    value: T
    settled: bool
    steps: int


async def poll[T](
    read: Callable[[], Awaitable[T]],
    step: Callable[[T], Awaitable[T]],
    *,
    settled: Callable[[T], bool],
    wait: Wait,
    delay: float,
    deadline: Deadline | None = None,
    limit: int | None = None,
    stopped: Callable[[], bool] = lambda: False,
) -> Polled[T]:
    """`read()` once; while not `settled`, wait `delay`, then `value = step(value)`; at most `limit` steps.

    Ends with the last value and whether it settled (`steps` counts the step calls). A deadline or a stop that arrives during
    a wait ends it before the step runs: no step starts after the deadline or a stop. `delay` is a fixed wait (a backoff
    belongs to the caller's `wait`). Errors from `read`, `step` or `settled` propagate; nothing is retried on an exception.
    """
    if delay < 0 or (limit is not None and limit < 0):
        message = "delay and limit must not be negative"
        raise ValueError(message)
    value, steps = await read(), 0
    while not settled(value):
        if (limit is not None and steps >= limit) or stopped() or (deadline is not None and deadline.expired()):
            return Polled(value=value, settled=False, steps=steps)
        await wait(delay)
        if stopped() or (deadline is not None and deadline.expired()):
            return Polled(value=value, settled=False, steps=steps)
        value, steps = await step(value), steps + 1
    return Polled(value=value, settled=True, steps=steps)
