"""The simulation interpreter: programs run as asyncio tasks on a seeded loop with a virtual clock.

``SimLoop`` never blocks: when the loop would wait, the clock jumps. It shuffles the ready queue with the seed, so a
seed picks one interleaving and the same seed replays it. Each effect takes a random virtual latency and may fail with
the world's ``fault_rate``; files and locks live in a :class:`World`, so nothing touches the machine.
"""

from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, assert_never, override

from any_plan.effects import Acquire, EffectFailedError, Read, Release, Run, Sleep, Unlink, Write

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from any_plan.effects import Effect, Program

__all__ = ["SimLoop", "SimResult", "World", "simulate"]

TIMEOUT_EXIT = 124


class _SimSelector:
    """Never blocks: a wait of ``timeout`` seconds moves the virtual clock instead."""

    def __init__(self, real: object, loop: SimLoop) -> None:
        self._real = real
        self._loop = loop

    def select(self, timeout: float | None = None) -> list[tuple[object, int]]:
        if timeout:
            self._loop.virtual_time += timeout
        return self._real.select(0)  # type: ignore[attr-defined]  # pyrefly: ignore[missing-attribute]

    def __getattr__(self, name: str) -> object:
        return getattr(self._real, name)


class SimLoop(asyncio.SelectorEventLoop):
    """An event loop with a virtual clock and a seeded ready-queue order."""

    def __init__(self, seed: int) -> None:
        super().__init__()
        self.virtual_time = 0.0
        self.rng = random.Random(seed)  # noqa: S311 - a simulation seed, not a secret
        self._selector = _SimSelector(self._selector, self)

    @override
    def time(self) -> float:
        return self.virtual_time

    def _run_once(self) -> None:
        ready = list(self._ready)  # type: ignore[attr-defined]  # pyrefly: ignore[missing-attribute]
        self.rng.shuffle(ready)
        self._ready.clear()  # type: ignore[attr-defined]  # pyrefly: ignore[missing-attribute]
        self._ready.extend(ready)  # type: ignore[attr-defined]  # pyrefly: ignore[missing-attribute]
        super()._run_once()  # pyrefly: ignore[missing-attribute]


@dataclass
class World:
    """The simulated machine: files, which lock each program holds, how slow and how faulty effects are."""

    files: dict[Path, bytes] = field(default_factory=dict)
    max_latency: float = 0.3
    fault_rate: float = 0.0
    proc_seconds: Mapping[tuple[str, ...], float] = field(default_factory=dict)
    log: list[tuple[float, str, Effect]] = field(default_factory=list)
    locks: dict[Path, asyncio.Lock] = field(default_factory=dict)
    held: dict[Path, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class SimResult:
    """What one seed did: each program's return value or the exception that ended it, the world, the virtual seconds."""

    seed: int
    returned: dict[str, object]
    raised: dict[str, BaseException]
    world: World
    seconds: float


async def _simulate_effect(effect: Effect, name: str, world: World, rng: random.Random) -> object:
    await asyncio.sleep(rng.uniform(0.0, world.max_latency))
    world.log.append((asyncio.get_running_loop().time(), name, effect))
    if rng.random() < world.fault_rate and not isinstance(effect, Release):
        raise EffectFailedError(effect)
    match effect:
        case Read(path):
            return world.files.get(path)
        case Write(path, data):
            world.files[path] = data
        case Unlink(path):
            world.files.pop(path, None)
        case Acquire(path, timeout):
            lock = world.locks.setdefault(path, asyncio.Lock())
            try:
                await asyncio.wait_for(lock.acquire(), timeout)
            except TimeoutError as error:
                raise EffectFailedError(effect) from error
            world.held[path] = name
        case Release(path):
            world.held.pop(path, None)
            world.locks[path].release()
        case Run(argv, timeout):
            wanted = world.proc_seconds.get(argv, 0.0)
            await asyncio.sleep(min(wanted, timeout))
            return TIMEOUT_EXIT if wanted > timeout else 0
        case Sleep(seconds):
            await asyncio.sleep(seconds)
        case _:
            assert_never(effect)
    return None


async def _drive(program: Program[Effect, object], name: str, world: World, rng: random.Random) -> object:
    try:
        pending = next(program)
        while True:
            try:
                response = await _simulate_effect(pending, name, world, rng)
            except EffectFailedError as error:
                pending = program.throw(error)
                continue
            pending = program.send(response)
    except StopIteration as stop:
        return stop.value


def simulate(programs: Mapping[str, Program[Effect, object]], world: World, seed: int) -> SimResult:
    """Run the named programs concurrently in ``world`` under ``seed``; the same seed gives the same :class:`SimResult`."""
    loop = SimLoop(seed)

    async def main() -> dict[str, object]:
        names = list(programs)
        done = await asyncio.gather(*(_drive(programs[n], n, world, loop.rng) for n in names), return_exceptions=True)
        return dict(zip(names, done, strict=True))

    try:
        everything = loop.run_until_complete(main())
        seconds = loop.virtual_time
    finally:
        loop.close()
    raised = {n: v for n, v in everything.items() if isinstance(v, BaseException)}
    returned = {n: v for n, v in everything.items() if n not in raised}
    return SimResult(seed, returned, raised, world, seconds)
