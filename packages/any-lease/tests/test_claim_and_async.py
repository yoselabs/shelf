"""try_claim serves a one-holder lock (slot custody, a single scheduler); probe_claim and aacquire."""

from __future__ import annotations

import asyncio
import os
from typing import TYPE_CHECKING

import pytest

from any_lease import Leases, LeaseTimeoutError

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def leases(tmp_path: Path) -> Leases:
    return Leases(tmp_path / "locks")


def test_a_claim_is_probed_without_being_taken_and_carries_the_holder_record(leases: Leases) -> None:
    assert leases.probe_claim("slot-1").held is False
    held = leases.try_claim("slot-1", label="slot", meta={"attempt": "a1", "role": "entry"})
    assert held is not None
    seen = leases.probe_claim("slot-1")
    assert seen.held
    assert seen.holder is not None
    assert (seen.holder.pid, seen.holder.label) == (os.getpid(), "slot")
    assert seen.holder.meta == {"attempt": "a1", "role": "entry", "name": "slot-1", "slot": 0}
    held.release()
    assert leases.probe_claim("slot-1").held is False
    again = leases.try_claim("slot-1")  # probing took nothing
    assert again is not None
    again.release()


def test_keys_are_independent(leases: Leases) -> None:
    one = leases.try_claim("rounds-a")
    assert one is not None
    two = leases.try_claim("rounds-b")
    assert two is not None
    assert leases.probe_claim("rounds-a").held
    one.release()
    two.release()


async def test_aacquire_queues_on_the_loop_and_wins_when_the_unit_frees(leases: Leases) -> None:
    first = await leases.aacquire("gpu", 1)
    queued = asyncio.Event()
    waiter = asyncio.ensure_future(leases.aacquire("gpu", 1, timeout=5, poll=0.01, on_wait=lambda _: queued.set()))
    await queued.wait()
    assert not waiter.done()
    first.release()
    second = await waiter
    assert second.waited > 0
    second.release()


async def test_aacquire_times_out_naming_the_occupants(leases: Leases) -> None:
    first = await leases.aacquire("gpu", 1, label="busy")
    with pytest.raises(LeaseTimeoutError) as caught:
        await leases.aacquire("gpu", 1, timeout=0.05, poll=0.01)
    assert [o.holder.label for o in caught.value.occupants if o.holder] == ["busy"]
    first.release()


async def test_cancelling_an_async_wait_holds_nothing(leases: Leases) -> None:
    first = await leases.aacquire("gpu", 1)
    queued = asyncio.Event()
    waiter = asyncio.ensure_future(leases.aacquire("gpu", 1, poll=0.01, on_wait=lambda _: queued.set()))
    await queued.wait()
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter
    first.release()
    free = await leases.aacquire("gpu", 1, timeout=0)
    free.release()
