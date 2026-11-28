"""A drain that serves: wake instead of polling, cancel a running handler, stop cleanly. Real time, short polls."""

from __future__ import annotations

import asyncio
import contextlib
from typing import TYPE_CHECKING

from any_work import CancelRequested, Claimed, ClassifiedError, Failure, Item, Kind, State, Wake, Work, drain

if TYPE_CHECKING:
    from pathlib import Path

LIMIT = 10  # seconds a test waits on an event before it fails instead of hanging


def state_of(work: Work, key: str) -> tuple[State, int]:
    row = work.state(key)
    assert row is not None
    return row.state, row.attempts


async def test_a_forever_drain_picks_up_fed_work_on_wake_without_waiting_for_the_poll(tmp_path: Path) -> None:
    work = Work(tmp_path / "w.db", tmp_path / "l")
    wake, stop, ran = Wake(), asyncio.Event(), asyncio.Event()

    async def handler(_: Claimed) -> None:
        ran.set()

    task = asyncio.create_task(drain(work, handler, idle_exit_s=None, poll_s=3600, wake=wake, stop=stop))
    await asyncio.sleep(0)
    work.add([Item("late")])
    wake.notify()
    await asyncio.wait_for(ran.wait(), LIMIT)  # a one-hour poll would not have got there
    stop.set()
    await task
    work.close()


async def test_a_notify_between_a_miss_and_the_sleep_is_not_lost() -> None:
    wake = Wake()
    seen = wake.generation
    wake.notify()
    assert wake.next(seen).done()
    assert not wake.next(wake.generation).done()


async def test_cancel_stops_a_running_handler_and_the_key_ends_cancelled_not_retried(tmp_path: Path) -> None:
    work = Work(tmp_path / "w.db", tmp_path / "l")
    work.add([Item("k"), Item("next", priority=1)])
    started, next_ran, unwound, stop = asyncio.Event(), asyncio.Event(), [], asyncio.Event()

    async def handler(c: Claimed) -> None:
        if c.key == "next":
            next_ran.set()
            return
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            unwound.append(c.key)  # the handler's own cleanup ran before the key was finished

    task = asyncio.create_task(drain(work, handler, idle_exit_s=None, poll_s=0.02, stop=stop))
    await asyncio.wait_for(started.wait(), LIMIT)
    assert work.cancel_key("k") == CancelRequested("k")
    await asyncio.wait_for(next_ran.wait(), LIMIT)  # the one worker moved on, so k's row is written
    assert unwound == ["k"]
    assert state_of(work, "k") == (State.CANCELLED, 1)
    stop.set()
    await task
    work.close()


async def test_a_handler_that_fails_while_being_cancelled_still_ends_cancelled(tmp_path: Path) -> None:
    work = Work(tmp_path / "w.db", tmp_path / "l")
    work.add([Item("k"), Item("next", priority=1)])
    started, next_ran, stop = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def handler(c: Claimed) -> None:
        if c.key == "next":
            next_ran.set()
            return
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            message = "cleanup failed"
            raise RuntimeError(message) from None

    task = asyncio.create_task(drain(work, handler, idle_exit_s=None, poll_s=0.02, stop=stop))
    await asyncio.wait_for(started.wait(), LIMIT)
    assert work.cancel_key("k") == CancelRequested("k")
    await asyncio.wait_for(next_ran.wait(), LIMIT)
    assert state_of(work, "k") == (State.CANCELLED, 1)
    stop.set()
    await task
    work.close()


async def test_stop_cancels_in_flight_handlers_and_leaves_their_keys_pending_with_no_attempt(tmp_path: Path) -> None:
    work = Work(tmp_path / "w.db", tmp_path / "l")
    work.add([Item("a"), Item("b")])
    stop, both, started = asyncio.Event(), asyncio.Event(), []

    async def handler(c: Claimed) -> None:
        started.append(c.key)
        if len(started) == 2:
            both.set()
        await asyncio.Event().wait()

    task = asyncio.create_task(drain(work, handler, concurrency=2, idle_exit_s=None, poll_s=0.02, stop=stop))
    await asyncio.wait_for(both.wait(), LIMIT)
    stop.set()
    await asyncio.wait_for(task, LIMIT)
    assert {(r.state, r.attempts) for r in work.rows()} == {(State.PENDING, 0)}
    work.close()


async def test_cancelling_the_drain_task_unwinds_handlers_and_keeps_keys_pending(tmp_path: Path) -> None:
    work = Work(tmp_path / "w.db", tmp_path / "l")
    work.add([Item("a")])
    started, unwound = asyncio.Event(), []

    async def handler(_: Claimed) -> None:
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            unwound.append(True)

    task = asyncio.create_task(drain(work, handler, idle_exit_s=None, poll_s=0.02))
    await asyncio.wait_for(started.wait(), LIMIT)
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    assert unwound == [True]
    assert state_of(work, "a") == (State.PENDING, 0)
    work.close()


async def test_a_handler_error_still_finishes_by_classification(tmp_path: Path) -> None:
    work = Work(tmp_path / "w.db", tmp_path / "l")
    work.add([Item("a")])

    async def handler(_: Claimed) -> None:
        raise ClassifiedError(Failure(Kind.PERMANENT, "bad spec"))

    await drain(work, handler, idle_exit_s=0.05, poll_s=0.01)
    row = work.state("a")
    assert row is not None
    assert (row.state, row.last_error) == (State.PERMANENT, "bad spec")
    work.close()
