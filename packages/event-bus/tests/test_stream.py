"""Snapshots: poll, diff, publish; the baseline, the error and resync protocol, the caps."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Generic, TypeVar

import pytest
from event_bus.stream import Error, Gone, Keyed, ReadFailedError, Resync, Row, Snapshots, Tail, Together, TooManySubscribersError, Upsert

T = TypeVar("T")


@dataclass
class Source(Generic[T]):
    """A read the test steers: what it returns, or what it raises."""

    value: T
    failure: Exception | None = None
    reads: int = 0

    async def __call__(self) -> T:
        self.reads += 1
        if self.failure is not None:
            raise self.failure
        return self.value


def board(source: Source[dict[str, int]]) -> Snapshots[dict[str, int]]:
    return Snapshots(source, Keyed(), interval=3600)


async def drain(sub, count: int) -> list:
    return [await asyncio.wait_for(sub.get(), 1) for _ in range(count)]


async def test_a_changed_and_a_vanished_key_are_told_and_an_unchanged_one_is_not() -> None:
    source = Source({"a": 1, "b": 1, "c": 1})
    hub = board(source)
    async with hub.subscribe() as sub:
        source.value = {"a": 1, "b": 2, "d": 1}
        await hub.poll()
        assert await drain(sub, 3) == [Upsert("b", 2), Upsert("d", 1), Gone("c")]


async def test_the_first_subscriber_takes_the_baseline_at_once() -> None:
    source = Source({"a": 1})
    hub = board(source)
    async with hub.subscribe() as sub:
        assert source.reads == 1
        source.value = {"a": 2}  # a change between connecting and the first interval is not lost
        await hub.poll()
        assert await drain(sub, 1) == [Upsert("a", 2)]


async def test_nothing_is_remembered_once_nobody_listens() -> None:
    source = Source({"a": 1})
    hub = board(source)
    async with hub.subscribe():
        pass
    source.value = {"a": 2}
    async with hub.subscribe() as sub:
        await hub.poll()  # the new baseline already holds a=2: no change to tell
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(sub.get(), 0.01)


async def test_a_failed_read_is_told_once_then_recovery_says_resync() -> None:
    source = Source({"a": 1})
    hub = board(source)
    async with hub.subscribe() as sub:
        source.failure = ReadFailedError("unavailable")
        await hub.poll()
        await hub.poll()
        source.failure = None
        await hub.poll()
        assert await drain(sub, 2) == [Error("unavailable"), Resync()]


async def test_an_unexpected_exception_is_told_with_its_type_and_the_poller_carries_on() -> None:
    source = Source({"a": 1}, failure=None)
    hub = board(source)
    async with hub.subscribe() as sub:
        source.failure = RuntimeError("boom")
        await hub.poll()
        assert await drain(sub, 1) == [Error("RuntimeError: boom")]
        source.failure = None
        await hub.poll()
        assert await drain(sub, 1) == [Resync()]


async def test_the_poller_runs_only_while_someone_listens() -> None:
    source = Source({"a": 1})
    hub = Snapshots(source, Keyed(), interval=0.01)
    before = asyncio.all_tasks()
    async with hub.subscribe() as sub:
        source.value = {"a": 2}
        assert await drain(sub, 1) == [Upsert("a", 2)]
    assert asyncio.all_tasks() == before


async def test_more_than_the_cap_is_refused_and_a_slow_subscriber_is_dropped() -> None:
    source = Source({"a": 0})
    hub = Snapshots(source, Keyed(), interval=3600, max_subscribers=2, depth=1)
    async with hub.subscribe() as slow, hub.subscribe() as quick:
        with pytest.raises(TooManySubscribersError):
            async with hub.subscribe():
                pass
        for n in (1, 2):
            source.value = {"a": n}
            await hub.poll()
            assert await drain(quick, 1) == [Upsert("a", n)]
        assert slow.dropped
        assert await slow.get() is None
        assert len(hub) == 1


async def test_identical_tail_rows_are_told_apart_by_how_often_they_stand() -> None:
    source: Source[tuple[str, ...]] = Source(("x",))
    hub = Snapshots(source, Tail(), interval=3600)
    async with hub.subscribe() as sub:
        source.value = ("x", "x", "y")
        await hub.poll()
        assert await drain(sub, 2) == [Row("x"), Row("y")]


async def test_together_diffs_each_part_of_a_tuple() -> None:
    source: Source[tuple[dict[str, int], tuple[str, ...]]] = Source(({"a": 1}, ("l",)))
    hub = Snapshots(source, Together(Keyed(), Tail()), interval=3600)
    async with hub.subscribe() as sub:
        source.value = ({"a": 2}, ("l", "m"))
        await hub.poll()
        assert await drain(sub, 2) == [Upsert("a", 2), Row("m")]
