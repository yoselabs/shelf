"""renew: a TTL claim kept alive; the beats and the stop are scripted on a fake clock."""

from __future__ import annotations

import asyncio
import threading
from typing import TYPE_CHECKING

import pytest

from any_lease import AsyncKeepAlive, Beat, KeepAlive, Word, akeeping, keeping

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

TTL = 300.0
EVERY = TTL / 3


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Stop:
    """``wait`` answers False (go on) ``rounds`` times, then True; every wait advances the clock by its timeout."""

    def __init__(self, clock: Clock, rounds: int) -> None:
        self.clock, self.rounds, self.waits, self.stopped = clock, rounds, 0, False

    def wait(self, timeout: float) -> bool:
        self.waits += 1
        if self.waits > self.rounds:
            return True
        self.clock.now += timeout
        return False

    def set(self) -> None:
        self.stopped = True


class Beats:
    """Answers the scripted beats in order (the last repeats); an exception instance is raised. Each takes ``takes`` seconds."""

    def __init__(self, clock: Clock, *script: Beat | Exception, takes: float = 0) -> None:
        self.clock, self.script, self.takes, self.calls = clock, list(script), takes, 0

    def __call__(self) -> Beat:
        answer = self.script[min(self.calls, len(self.script) - 1)]
        self.calls += 1
        self.clock.now += self.takes
        if isinstance(answer, Exception):
            raise answer
        return answer


H, L, U = Beat.HELD, Beat.LOST, Beat.UNRENEWED
BUG = TypeError("bug")


@pytest.mark.parametrize(
    ("script", "takes", "rounds", "word", "calls"),
    [
        ((H,), 0, 5, Word.HELD, 6),
        ((H,), 30, 5, Word.HELD, 6),
        ((H, L, H), 0, 5, Word.LOST, 2),
        ((U,), 0, 5, Word.UNRENEWED, 6),
        ((U, H), 0, 5, Word.HELD, 6),
        ((H, U, H), 0, 5, Word.HELD, 6),
        ((H, U, U, H), 0, 5, Word.UNRENEWED, 6),
        ((H, U, U, H), 30, 5, Word.UNRENEWED, 6),
        ((H, U), 0, 2, Word.HELD, 3),
        ((H, BUG, H), 0, 5, Word.FAULT, 2),
        ((BUG,), 0, 5, Word.FAULT, 1),
    ],
    ids=[
        "all_held",
        "all_held_slowly",
        "lost_stops_beating",
        "never_held",
        "held_after_one_failure",
        "one_failure",
        "two_failures_then_held",
        "two_timeouts_then_held",
        "stopped_before_the_ttl",
        "fault",
        "fault_before_anything",
    ],
)
def test_one_renewal_then_the_loop_record_one_word(
    script: tuple[Beat | Exception, ...], takes: float, rounds: int, word: Word, calls: int
) -> None:
    clock = Clock()
    beats, stop = Beats(clock, *script, takes=takes), Stop(clock, rounds)
    alive = KeepAlive(beats, ttl=TTL, clock=clock, stop=stop)
    alive.renew()
    alive.run()
    assert alive.word() is word
    assert beats.calls == calls


def test_a_lapse_is_also_judged_when_the_word_is_asked() -> None:
    clock = Clock()
    alive = KeepAlive(Beats(clock, H, U), ttl=TTL, clock=clock, stop=Stop(clock, 2))
    alive.renew()
    alive.run()
    assert alive.word() is Word.HELD
    clock.now += EVERY  # a whole TTL after the last held beat began
    assert alive.word() is Word.UNRENEWED


def test_a_first_renewal_that_finds_the_claim_lost_ends_the_loop_before_it_waits() -> None:
    clock = Clock()
    beats, stop = Beats(clock, L), Stop(clock, 5)
    alive = KeepAlive(beats, ttl=TTL, clock=clock, stop=stop)
    alive.renew()
    alive.run()
    assert (alive.word(), beats.calls, stop.waits) == (Word.LOST, 1, 0)


@pytest.mark.parametrize("script", [(L, BUG), (BUG, L)])
def test_a_lost_claim_outranks_a_fault_in_either_order(script: tuple[Beat | Exception, ...]) -> None:
    clock = Clock()
    alive = KeepAlive(Beats(clock, *script), ttl=TTL, clock=clock, stop=Stop(clock, 5))
    alive.renew()
    alive.renew()
    assert alive.word() is Word.LOST


def test_a_slow_renewal_is_judged_from_its_start() -> None:
    clock = Clock()
    start = clock.now
    alive = KeepAlive(Beats(clock, H, takes=30), ttl=TTL, clock=clock)
    alive.renew()
    clock.now = start + TTL - 1
    assert alive.word() is Word.HELD
    clock.now += 1
    assert alive.word() is Word.UNRENEWED


def test_a_renewal_ending_at_the_previous_leases_expiry_keeps_the_lapse() -> None:
    clock = Clock()
    beats = Beats(clock, H)
    alive = KeepAlive(beats, ttl=TTL, clock=clock)
    alive.renew()
    clock.now += TTL - 1
    beats.takes = 1
    alive.renew()
    assert alive.word() is Word.UNRENEWED
    alive.renew()
    assert alive.word() is Word.UNRENEWED


def test_the_default_interval_is_a_third_of_the_ttl_and_a_ttl_must_be_positive() -> None:
    assert KeepAlive(lambda: H, ttl=90).every == pytest.approx(30)
    with pytest.raises(ValueError, match="ttl"):
        KeepAlive(lambda: H, ttl=0)


def test_keeping_runs_a_daemon_thread_and_stops_and_joins_it_on_exit() -> None:
    event, waiting = threading.Event(), threading.Event()

    class Watched:
        def wait(self, timeout: float) -> bool:
            waiting.set()
            return event.wait(timeout)

        def set(self) -> None:
            event.set()

    clock = Clock()
    beats = Beats(clock, H)
    alive = KeepAlive(beats, ttl=TTL, every=1e9, clock=clock, stop=Watched())
    with keeping(alive) as kept:
        assert kept is alive
        assert waiting.wait(5)
        assert any(t.name == "any-lease-renew" and t.daemon for t in threading.enumerate())
    assert event.is_set()
    assert beats.calls == 0
    assert not any(t.name == "any-lease-renew" for t in threading.enumerate())


class AsyncBeats:
    def __init__(self, clock: Clock, *script: Beat | Exception) -> None:
        self.clock, self.script, self.calls = clock, list(script), 0

    async def __call__(self) -> Beat:
        answer = self.script[min(self.calls, len(self.script) - 1)]
        self.calls += 1
        if isinstance(answer, Exception):
            raise answer
        return answer


def _sleeper(clock: Clock) -> Callable[[float], Awaitable[None]]:
    async def sleep(seconds: float) -> None:
        clock.now += seconds
        await asyncio.sleep(0)

    return sleep


async def test_the_async_keep_alive_renews_in_a_task_until_the_block_ends() -> None:
    clock, enough = Clock(), asyncio.Event()
    beats = AsyncBeats(clock, H)

    async def beat() -> Beat:
        answer = await beats()
        if beats.calls >= 3:
            enough.set()
        return answer

    alive = AsyncKeepAlive(beat, ttl=TTL, clock=clock, sleep=_sleeper(clock))
    async with akeeping(alive):
        await enough.wait()
        assert len(asyncio.all_tasks()) == 2  # this test and the renewing task
    assert len(asyncio.all_tasks()) == 1  # the task ended with the block
    assert alive.word() is Word.HELD


async def test_the_async_keep_alive_stops_on_loss_and_keeps_a_fault() -> None:
    clock = Clock()
    lost = AsyncKeepAlive(AsyncBeats(clock, H, L), ttl=TTL, clock=clock, sleep=_sleeper(clock))
    await lost.renew()
    await lost.renew()
    assert lost.word() is Word.LOST
    broken = AsyncKeepAlive(AsyncBeats(clock, BUG), ttl=TTL, clock=clock, sleep=_sleeper(clock))
    await broken.renew()
    assert broken.word() is Word.FAULT


async def test_the_async_lapse_is_judged_like_the_sync_one() -> None:
    clock = Clock()
    alive = AsyncKeepAlive(AsyncBeats(clock, H), ttl=TTL, clock=clock)
    await alive.renew()
    clock.now += TTL
    assert alive.word() is Word.UNRENEWED
