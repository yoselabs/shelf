"""The simulation interpreter: seeded interleavings on a virtual clock, async really run."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

from any_plan import Acquire, Program, Read, Release, Run, Sleep, Unlink, World, do, simulate
from any_plan.pilot_mailbox import take, take_unlocked

PATH, LOCK = Path("box"), Path("box.lock")


type Taker = Callable[[Path, Path], Program[Acquire | Read | Unlink | Release, bytes | None]]


def _race(taker: Taker, seed: int) -> list[object]:
    result = simulate({"a": taker(PATH, LOCK), "b": taker(PATH, LOCK)}, World(files={PATH: b"msg"}), seed)
    return [result.returned["a"], result.returned["b"]]


def test_a_locked_take_hands_the_message_to_exactly_one_taker_on_every_seed() -> None:
    for seed in range(100):
        got = _race(take, seed)
        assert sorted(g is not None for g in got) == [False, True], seed


def test_the_unlocked_take_hands_it_to_both_on_some_seeds_and_the_seed_replays() -> None:
    bad = [seed for seed in range(100) if all(g is not None for g in _race(take_unlocked, seed))]
    assert bad
    assert _race(take_unlocked, bad[0]) == _race(take_unlocked, bad[0])


def test_the_clock_is_virtual() -> None:
    def prog() -> Program[Sleep, str]:
        for _ in range(3):
            yield from do(Sleep(3600.0))
        return "done"

    started = time.perf_counter()
    result = simulate({"p": prog()}, World(max_latency=0.0), seed=0)
    assert result.returned == {"p": "done"}
    assert result.seconds >= 10800.0
    assert time.perf_counter() - started < 5.0


def test_a_process_slower_than_its_timeout_exits_124() -> None:
    def prog() -> Program[Run, int]:
        return (yield from do(Run(("slow",), 5.0)))

    result = simulate({"p": prog()}, World(max_latency=0.0, proc_seconds={("slow",): 60.0}), seed=0)
    assert result.returned == {"p": 124}
    assert result.seconds < 10.0


def test_injected_faults_reach_the_program_as_failures() -> None:
    def prog() -> Program[Read | Unlink, int]:
        yield from do(Read(PATH))
        yield from do(Unlink(PATH))
        return 1

    outcomes = [simulate({"p": prog()}, World(fault_rate=0.5), seed) for seed in range(30)]
    assert any(r.raised for r in outcomes)
    assert any(r.returned for r in outcomes)
