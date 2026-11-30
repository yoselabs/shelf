"""The loop: claim, run the handler under watch, finish by what it did, stop when told or after a quiet spell."""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

from any_work.model import ClassifiedError, Failure, Kind

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from any_work.wake import Wake
    from any_work.work import Claimed, Work


async def drain(
    work: Work,
    handler: Callable[[Claimed], Awaitable[None]],
    *,
    concurrency: int = 1,
    idle_exit_s: float | None = 30.0,
    poll_s: float = 1.0,
    kind: str | None = None,
    wake: Wake | None = None,
    stop: asyncio.Event | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Run ``handler`` over claimable items with ``concurrency`` workers.

    The handler returns for ok, raises :class:`ClassifiedError` for a classified failure, and any other exception ends the item as an
    unknown failure. The handler commits its result before it returns.

    Waiting: with nothing claimable a worker sleeps ``poll_s`` (``wake.notify()`` ends the sleep at once), and returns after
    ``idle_exit_s`` of that; ``idle_exit_s=None`` never returns on its own, which is a server's drain. An item whose retry lies
    further ahead than ``idle_exit_s`` is left for the next drain.

    Cancellation: while a handler runs, the drain checks the key's cancel request every ``poll_s`` (and at each ``wake.notify()``);
    on a request, from this process or any other, it cancels the handler task, waits for it to unwind (a handler that runs a
    subprocess stops it on ``CancelledError``), and ends the key ``cancelled``. A handler that completes first ends it as it would.

    Stop: setting ``stop`` (or cancelling the drain task) claims nothing more and cancels in-flight handlers; their keys are released
    still pending with no attempt recorded, as after a crash. ``drain`` returns once every handler has unwound.
    """

    async def worker() -> None:
        idle_since = clock()
        while stop is None or not stop.is_set():
            seen = 0 if wake is None else wake.generation
            claimed = work.claim(kind)
            if claimed is None:
                if idle_exit_s is not None and clock() - idle_since >= idle_exit_s:
                    return
                await _nap(sleep, poll_s, wake, seen, stop)
                continue
            with claimed:
                await _run(handler, claimed, poll_s=poll_s, wake=wake, stop=stop, sleep=sleep)
            idle_since = clock()

    async with asyncio.TaskGroup() as group:
        for _ in range(concurrency):
            group.create_task(worker())


async def _nap(
    sleep: Callable[[float], Awaitable[None]],
    seconds: float,
    wake: Wake | None,
    seen: int,
    stop: asyncio.Event | None,
    *also: asyncio.Future[object],
) -> None:
    """Wait for the first of: ``seconds`` slept, a notify after generation ``seen``, ``stop``, or any of ``also``."""
    waits: list[asyncio.Future[object]] = [asyncio.ensure_future(sleep(seconds)), *also]
    if wake is not None:
        waits.append(wake.next(seen))  # type: ignore[arg-type]
    if stop is not None:
        waits.append(asyncio.ensure_future(stop.wait()))
    try:
        await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
    finally:
        losers = [w for w in waits if not w.done() and w not in also]
        for loser in losers:
            loser.cancel()
        if losers:
            await asyncio.gather(*losers, return_exceptions=True)


async def _run(
    handler: Callable[[Claimed], Awaitable[None]],
    claimed: Claimed,
    *,
    poll_s: float,
    wake: Wake | None,
    stop: asyncio.Event | None,
    sleep: Callable[[float], Awaitable[None]],
) -> None:
    task = asyncio.ensure_future(handler(claimed))
    try:
        while not task.done() and not claimed.cancel_requested() and (stop is None or not stop.is_set()):
            seen = 0 if wake is None else wake.generation
            await _nap(sleep, poll_s, wake, seen, stop, task)  # type: ignore[arg-type]
    finally:
        if not task.done():
            task.cancel()
        await asyncio.shield(asyncio.gather(task, return_exceptions=True))
    if claimed.finished:
        return
    if task.cancelled():
        if claimed.cancel_requested():
            claimed.finish_cancelled()
        return  # stopped from outside: the key stays pending, released by the caller's ``with``
    claimed.finish(_outcome(task))


def _outcome(task: asyncio.Future[None]) -> Failure | None:
    error = task.exception()
    if error is None:
        return None
    if isinstance(error, ClassifiedError):
        return error.failure
    if isinstance(error, Exception):
        return Failure(Kind.UNKNOWN, f"{type(error).__name__}: {error}")
    raise error  # KeyboardInterrupt, SystemExit: not a handler failure
