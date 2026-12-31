from __future__ import annotations

import json
import math
import os
import resource
from dataclasses import dataclass
from pathlib import Path
from time import monotonic, sleep
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

SAMPLE_SECONDS = 0.5
CACHE_SECONDS = 3
CPU_COUNTERS = 8
BUSY_ENV = "GATE_RUNNER_BUSY"


@dataclass(frozen=True)
class CpuActivity:
    busy: float
    wall: float
    children: float
    cores: int


def _children_cpu() -> float:
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def read_activity(
    stat: Path = Path("/proc/stat"),
    *,
    cpus: frozenset[int] | None = None,
    ticks: int | None = None,
    clock: Callable[[], float] = monotonic,
    children: Callable[[], float] = _children_cpu,
) -> CpuActivity:
    selected = affinity() if cpus is None else cpus
    frequency = os.sysconf("SC_CLK_TCK") if ticks is None else ticks
    if frequency <= 0 or not selected:
        message = "invalid CPU counter frequency or affinity"
        raise ValueError(message)
    counters = _cpu_counters(stat, selected)
    return CpuActivity(sum(total - idle for total, idle in counters.values()) / frequency, clock(), children(), len(selected))


def at_start(env: Mapping[str, str], cache: Path, activity: Callable[[Path], float], say: Callable[[str], None]) -> dict[str, str]:
    child = dict(env)
    if BUSY_ENV not in child:
        try:
            child[BUSY_ENV] = str(activity(cache))
        except (OSError, ValueError) as error:
            say(f"gate: CPU activity unavailable at start ({error}); pools measuring live")
    return child


def inherited_busy(env: Mapping[str, str], cpus: int, activity: Callable[[], float]) -> float:
    if BUSY_ENV not in env:
        return activity()
    busy = float(env[BUSY_ENV])
    if not math.isfinite(busy) or not 0 <= busy <= cpus:
        message = f"invalid {BUSY_ENV}: {env[BUSY_ENV]!r} for {cpus} CPUs"
        raise ValueError(message)
    return busy


def affinity() -> frozenset[int]:
    get_affinity = getattr(os, "sched_getaffinity", None)
    return frozenset(get_affinity(0)) if get_affinity is not None else frozenset(range(os.cpu_count() or 1))


def _cpu_counters(path: Path, cpus: frozenset[int]) -> dict[int, tuple[int, int]]:
    found: dict[int, tuple[int, int]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        name, *columns = line.split()
        if not name.startswith("cpu") or not name[3:].isdigit() or int(name[3:]) not in cpus:
            continue
        values = [int(value) for value in columns[:CPU_COUNTERS]]
        if len(values) != CPU_COUNTERS or min(values) < 0:
            message = "invalid CPU counters"
            raise ValueError(message)
        found[int(name[3:])] = sum(values), values[3] + values[4]
    if found.keys() != cpus:
        message = "affinity CPUs missing from /proc/stat"
        raise ValueError(message)
    return found


def measure(
    cache: Path,
    cpus: frozenset[int],
    stat: Path = Path("/proc/stat"),
    *,
    pause: Callable[[float], None] = sleep,
    clock: Callable[[], float] = monotonic,
) -> float:
    now = clock()
    try:
        row = json.loads(cache.read_text(encoding="utf-8"))
        busy = float(row["busy"])
        if row["cpus"] == sorted(cpus) and 0 <= now - float(row["at"]) < CACHE_SECONDS and math.isfinite(busy) and 0 <= busy <= len(cpus):
            return busy
    except (OSError, ValueError, KeyError, TypeError):
        row = None
    before = _cpu_counters(stat, cpus)
    pause(SAMPLE_SECONDS)
    after = _cpu_counters(stat, cpus)
    total = idle = 0
    for cpu in cpus:
        elapsed = after[cpu][0] - before[cpu][0]
        resting = after[cpu][1] - before[cpu][1]
        if elapsed <= 0 or not 0 <= resting <= elapsed:
            message = "CPU counters did not advance"
            raise ValueError(message)
        total += elapsed
        idle += resting
    busy = len(cpus) * (1 - idle / total)
    cache.write_text(json.dumps({"at": clock(), "cpus": sorted(cpus), "busy": busy}), encoding="utf-8")
    return busy
