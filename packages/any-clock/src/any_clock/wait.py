"""Stop-aware waiting: `ticks` (periodic work) and `pause` (one wait that may end early). Owns no thread, signal, process or state."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable

    from any_clock._types import Clock, Wait


class Paused(StrEnum):
    """Why `pause` returned."""

    ELAPSED = "elapsed"
    STOPPED = "stopped"
    WOKEN = "woken"


def event_wait(event: asyncio.Event) -> Wait:
    """A wait that returns early when `event` is set: pair it with `stopped=event.is_set`."""

    async def wait(seconds: float) -> None:
        with suppress(TimeoutError):
            await asyncio.wait_for(event.wait(), seconds)

    return wait


def _positive(name: str, value: float) -> None:
    if not value > 0:  # also rejects NaN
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
    """Yield 0, 1, 2... once per `interval` seconds; the loop body is the work.

    The delay is measured after the work (the next wait starts when the body returns), so a slow body never causes a
    catch-up burst. `stopped` is checked before each wait and again before each yield, so work never starts after a stop.
    The iteration ends on stop, or when `clock()` reaches `deadline` (a wait never runs past it).
    `first_delay` is the wait before the first tick (default `interval`; 0 yields it at once).
    A non-positive interval raises `ValueError` now, not at the first iteration.
    """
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
    """Wait `delay` seconds, unless a stop is asked (`STOPPED`) or `wake()` turns true (`WOKEN`); else `ELAPSED`.

    `wake` is polled every `every` seconds (required with `wake`); it is not called before the first wait and a `wake`
    that raises propagates. The stop is checked before every wait.
    """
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
