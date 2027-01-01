from __future__ import annotations

import math
import tempfile
from dataclasses import dataclass
from pathlib import Path
from time import monotonic, sleep
from typing import TYPE_CHECKING

from gate_runner.cpu_activity import CpuActivity, affinity, measure, read_activity

if TYPE_CHECKING:
    from collections.abc import Callable


@dataclass(frozen=True)
class MeasurementFailed:
    error: OSError | ValueError


def _probe_load[Reading](probe: Callable[[], Reading]) -> Reading | MeasurementFailed:
    try:
        return probe()
    except (OSError, ValueError) as error:
        return MeasurementFailed(error)


def overloaded(busy: float, cores: int) -> bool:
    if not math.isfinite(busy) or busy < 0 or cores < 1:
        message = "invalid machine load"
        raise ValueError(message)
    return busy > cores / 2


def probe() -> bool:
    cpus = affinity()
    with tempfile.TemporaryDirectory(prefix="gate-load-") as scratch:
        busy = measure(Path(scratch) / "activity.json", cpus)
    return overloaded(busy, len(cpus))


@dataclass
class QuietMachine:
    probe: Callable[[], bool] = probe
    pause: Callable[[float], None] = sleep
    clock: Callable[[], float] = monotonic
    read: Callable[[], CpuActivity] = read_activity

    def begin(self, say: Callable[[str], None]) -> CpuActivity | None:
        reading = _probe_load(self.read)
        if isinstance(reading, MeasurementFailed):
            say(f"Machine load measurement failed ({reading.error}); judging CPU limit as usual")
            return None
        return reading

    def finish(self, start: CpuActivity | None, say: Callable[[str], None]) -> bool | None:
        end = self.begin(say)
        if start is None or end is None:
            return None
        wall = end.wall - start.wall
        busy = end.busy - start.busy
        own = end.children - start.children
        if (
            not all(math.isfinite(n) for n in (wall, busy, own))
            or min(busy, own) < 0
            or wall <= 0
            or end.cores < 1
            or start.cores != end.cores
        ):
            say("Machine load measurement failed (invalid CPU window); judging CPU limit as usual")
            return None
        return overloaded(max(0.0, busy - own) / wall, end.cores)

    def sample(self, say: Callable[[str], None]) -> bool | None:
        reading = _probe_load(self.probe)
        if isinstance(reading, MeasurementFailed):
            say(f"Machine load measurement failed ({reading.error}); judging CPU limit as usual")
            return None
        return reading

    def wait(self, say: Callable[[str], None]) -> bool | None:
        deadline = self.clock() + 30.0
        busy = self.sample(say)
        if busy:
            say("Waiting up to 30 seconds for machine load to drop before CPU rerun")
        while busy:
            remaining = deadline - self.clock()
            if remaining <= 0:
                break
            self.pause(min(2.0, remaining))
            busy = self.sample(say)
        return busy
