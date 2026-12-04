from __future__ import annotations

import asyncio

import pytest

from any_clock import Paused, event_wait, pause, ticks
from any_clock.testing import FakeClock


async def test_ticks_wait_before_each_tick_and_measure_the_delay_after_the_work() -> None:
    fake = FakeClock()
    seen: list[tuple[int, float]] = []
    async for number in ticks(10, clock=fake.clock, wait=fake.wait, stopped=lambda: len(seen) == 3):
        seen.append((number, fake.now))
        fake.advance(25)  # slow work: no catch-up burst, the next wait is a full interval again
    assert seen == [(0, 1010.0), (1, 1045.0), (2, 1080.0)]
    assert fake.waits == [10, 10, 10]


async def test_ticks_never_yield_work_after_a_stop_even_one_raised_during_the_wait() -> None:
    fake = FakeClock()
    stop = {"now": False}

    async def wait(seconds: float) -> None:
        await fake.wait(seconds)
        stop["now"] = True  # the stop arrives while waiting

    assert [n async for n in ticks(5, clock=fake.clock, wait=wait, stopped=lambda: stop["now"])] == []


async def test_ticks_stopped_before_the_first_wait_never_wait() -> None:
    fake = FakeClock()
    assert [n async for n in ticks(5, clock=fake.clock, wait=fake.wait, stopped=lambda: True, first_delay=0)] == []
    assert fake.waits == []


async def test_ticks_first_delay_zero_yields_first_tick_without_waiting() -> None:
    fake = FakeClock()
    out: list[int] = []
    async for n in ticks(5, clock=fake.clock, wait=fake.wait, stopped=lambda: len(out) == 2, first_delay=0):
        out.append(n)  # noqa: PERF401 (the stop predicate reads `out` while it grows)
    assert out == [0, 1]
    assert fake.waits == [5]


async def test_ticks_end_at_the_deadline_and_never_wait_past_it() -> None:
    fake = FakeClock(0.0)
    out = [n async for n in ticks(10, clock=fake.clock, wait=fake.wait, stopped=lambda: False, deadline=25.0)]
    assert out == [0, 1]
    assert fake.waits == [10, 10, 5]


@pytest.mark.parametrize("interval", [0, -1, float("nan")])
def test_ticks_refuse_a_non_positive_interval_at_call_time(interval: float) -> None:
    fake = FakeClock()
    with pytest.raises(ValueError, match="interval"):
        ticks(interval, clock=fake.clock, wait=fake.wait, stopped=lambda: False)


async def test_event_wait_wakes_early_on_stop_and_times_out_otherwise() -> None:
    stop = asyncio.Event()
    wait = event_wait(stop)
    await wait(0.01)  # timeout is not an error
    asyncio.get_running_loop().call_later(0.01, stop.set)
    await asyncio.wait_for(wait(30), 5)  # returns long before 30 s
    assert stop.is_set()


async def test_ticks_over_an_event_stop_ends_when_it_is_set() -> None:
    stop = asyncio.Event()
    out: list[int] = []
    async for n in ticks(0.001, clock=lambda: 0.0, wait=event_wait(stop), stopped=stop.is_set):
        out.append(n)
        if n == 2:
            stop.set()
    assert out == [0, 1, 2]


async def test_pause_elapses_fully() -> None:
    fake = FakeClock()
    assert await pause(10, clock=fake.clock, wait=fake.wait, stopped=lambda: False) is Paused.ELAPSED
    assert fake.waits == [10]


async def test_pause_ends_on_stop_before_and_during_the_wait() -> None:
    fake = FakeClock()
    assert await pause(10, clock=fake.clock, wait=fake.wait, stopped=lambda: True) is Paused.STOPPED
    assert fake.waits == []
    flags = iter([False, True])
    assert await pause(10, clock=fake.clock, wait=fake.wait, stopped=lambda: next(flags)) is Paused.STOPPED


async def test_pause_wakes_when_the_check_turns_true_and_never_checks_before_waiting() -> None:
    fake = FakeClock()
    calls: list[float] = []

    def wake() -> bool:
        calls.append(fake.now)
        return len(calls) == 3

    result = await pause(100, clock=fake.clock, wait=fake.wait, stopped=lambda: False, wake=wake, every=2)
    assert result is Paused.WOKEN
    assert calls == [1002.0, 1004.0, 1006.0]


async def test_pause_clips_the_last_check_wait_to_the_delay() -> None:
    fake = FakeClock()
    result = await pause(5, clock=fake.clock, wait=fake.wait, stopped=lambda: False, wake=lambda: False, every=2)
    assert result is Paused.ELAPSED
    assert fake.waits == [2, 2, 1]


async def test_pause_wake_and_every_go_together_and_delay_is_positive() -> None:
    fake = FakeClock()
    with pytest.raises(ValueError, match="together"):
        await pause(1, clock=fake.clock, wait=fake.wait, stopped=lambda: False, wake=lambda: True)
    with pytest.raises(ValueError, match="delay"):
        await pause(0, clock=fake.clock, wait=fake.wait, stopped=lambda: False)
