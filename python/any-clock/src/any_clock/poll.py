from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from any_clock._types import Clock, Wait


@dataclass(frozen=True)
class Deadline:
    at: float
    clock: Clock

    @classmethod
    def after(cls, seconds: float, clock: Clock) -> Deadline:
        return cls(clock() + seconds, clock)

    def remaining(self) -> float:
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
