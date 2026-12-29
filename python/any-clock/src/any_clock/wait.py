from __future__ import annotations

import asyncio
from contextlib import suppress
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable

    from any_clock._types import Clock, Wait


class Paused(StrEnum):
    ELAPSED = "elapsed"
    STOPPED = "stopped"
    WOKEN = "woken"


def event_wait(event: asyncio.Event) -> Wait:

    async def wait(seconds: float) -> None:
        with suppress(TimeoutError):
            await asyncio.wait_for(event.wait(), seconds)

    return wait


def _positive(name: str, value: float) -> None:
    if not value > 0:
        message = f"{name} must be positive, got {value!r}"
        raise ValueError(message)


def ticks(
    interval: float,
    *,
    clock: Clock,
    wait: Wait,
    stopped: Callable[[], bool],
    deadline: float | None = None,
    first_delay: float | None = None,
) -> AsyncIterator[int]:
    _positive("interval", interval)
    if first_delay is not None and not first_delay >= 0:
        message = f"first_delay must not be negative, got {first_delay!r}"
        raise ValueError(message)
    first = interval if first_delay is None else first_delay
    return _ticks(interval, clock=clock, wait=wait, stopped=stopped, deadline=deadline, first=first)


async def _ticks(
    interval: float, *, clock: Clock, wait: Wait, stopped: Callable[[], bool], deadline: float | None, first: float
) -> AsyncIterator[int]:
    number = 0
    while True:
        if stopped() or (deadline is not None and clock() >= deadline):
            return
        delay = first if number == 0 else interval
        if delay > 0:
            await wait(delay if deadline is None else min(delay, deadline - clock()))
            if stopped() or (deadline is not None and clock() >= deadline):
                return
        yield number
        number += 1


async def pause(
    delay: float,
    *,
    clock: Clock,
    wait: Wait,
    stopped: Callable[[], bool],
    wake: Callable[[], bool] | None = None,
    every: float | None = None,
) -> Paused:
    _positive("delay", delay)
    if (wake is None) != (every is None):
        message = "wake and every go together"
        raise ValueError(message)
    if every is not None:
        _positive("every", every)
    due = clock() + delay
    while not stopped():
        left = due - clock()
        if left <= 0:
            return Paused.ELAPSED
        await wait(left if every is None else min(every, left))
        if stopped():
            break
        if wake is not None and wake():
            return Paused.WOKEN
    return Paused.STOPPED
