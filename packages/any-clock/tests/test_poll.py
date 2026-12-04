from __future__ import annotations

import pytest

from any_clock import Deadline, poll
from any_clock.testing import FakeClock


def test_deadline_remaining_expired_and_after() -> None:
    fake = FakeClock(100.0)
    deadline = Deadline.after(60, fake.clock)
    assert (deadline.at, deadline.remaining(), deadline.expired()) == (160.0, 60.0, False)
    fake.advance(60)
    assert (deadline.remaining(), deadline.expired()) == (0.0, True)
    fake.advance(10)
    assert deadline.remaining() == 0.0


class Source:
    def __init__(self, settles_at: int) -> None:
        self.settles_at, self.steps = settles_at, 0

    async def read(self) -> int:
        return 0

    async def step(self, value: int) -> int:
        self.steps += 1
        return value + 1

    def settled(self, value: int) -> bool:
        return value >= self.settles_at


async def test_poll_returns_settled_without_waiting() -> None:
    fake, src = FakeClock(), Source(0)
    done = await poll(src.read, src.step, settled=src.settled, wait=fake.wait, delay=2)
    assert (done.value, done.settled, done.steps, fake.waits) == (0, True, 0, [])


async def test_poll_steps_until_settled_with_a_fixed_wait_before_each() -> None:
    fake, src = FakeClock(), Source(3)
    done = await poll(src.read, src.step, settled=src.settled, wait=fake.wait, delay=2)
    assert (done.value, done.settled, done.steps, fake.waits) == (3, True, 3, [2, 2, 2])


async def test_poll_caps_the_steps_at_the_limit() -> None:
    fake, src = FakeClock(), Source(99)
    done = await poll(src.read, src.step, settled=src.settled, wait=fake.wait, delay=2, limit=5)
    assert (done.value, done.settled, done.steps, src.steps) == (5, False, 5, 5)


async def test_poll_never_steps_past_the_deadline_even_one_reached_during_the_wait() -> None:
    fake, src = FakeClock(0.0), Source(99)
    deadline = Deadline.after(5, fake.clock)
    done = await poll(src.read, src.step, settled=src.settled, wait=fake.wait, delay=2, deadline=deadline)
    assert (done.value, done.settled, done.steps) == (2, False, 2)  # waits end at 2, 4, 6: the third step never runs
    assert src.steps == 2


async def test_poll_stops_on_a_stop_and_does_not_retry_an_exception() -> None:
    fake, src = FakeClock(), Source(99)
    done = await poll(src.read, src.step, settled=src.settled, wait=fake.wait, delay=1, stopped=lambda: True)
    assert (done.steps, done.settled) == (0, False)

    async def boom(_: int) -> int:
        message = "bad"
        raise RuntimeError(message)

    with pytest.raises(RuntimeError):
        await poll(src.read, boom, settled=src.settled, wait=fake.wait, delay=1)


async def test_poll_refuses_negative_delay_or_limit() -> None:
    fake, src = FakeClock(), Source(1)
    with pytest.raises(ValueError, match="negative"):
        await poll(src.read, src.step, settled=src.settled, wait=fake.wait, delay=-1)
