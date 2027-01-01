from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from stream_proc import capture, proctable

from gate_runner.gate_lease import serial_slot
from gate_runner.linux_memory import available_bytes, run_limit

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["Resources", "detect", "serial_slot", "too_wide", "workers"]

PER_WORKER_TESTS = 150
RAM_PER_WORKER_GB = 0.5
DEFAULT_CAP = 8
WIDE_SHARE = 0.5


@dataclass(frozen=True)
class Resources:
    cpus: int
    ram_gb: float
    load: float = 0.0
    fair_share: int | None = None
    busy: float | None = None
    claimed: int = 0
    source: str = "load"
    starting: int = 0

    @property
    def available_cpus(self) -> int:
        if self.fair_share is not None and self.busy is None:
            return self.fair_share
        busy = self.load if self.busy is None else self.busy
        floor = min(self.cpus // 4, self.cpus - self.claimed)
        available = max(1, floor, self.cpus - math.ceil(max(busy + self.starting, self.claimed)))
        return min(available, self.fair_share) if self.fair_share is not None else available


def enforced_memory_limit() -> int | None:
    return run_limit() if proctable.has_table() else None


def detect(*, memory_limit: Callable[[], int | None] = enforced_memory_limit) -> Resources:
    cpus = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1)
    free = _free_gb()
    limit = memory_limit()
    return Resources(cpus=cpus, ram_gb=free if limit is None else min(free, limit / 1024**3), load=os.getloadavg()[0])


def _free_gb() -> float:
    size = os.sysconf("SC_PAGE_SIZE")
    if "SC_AVPHYS_PAGES" in os.sysconf_names:
        free = os.sysconf("SC_AVPHYS_PAGES") * size
        return available_bytes(free) / 1024**3
    out = capture(["vm_stat"], timeout=10.0).text
    pages = sum(int(m[1]) for m in re.finditer(r"Pages (?:free|inactive|speculative):\s+(\d+)", out))
    return pages * size / 1024**3


def workers(
    tests: int,
    resources: Resources,
    *,
    cap: int = DEFAULT_CAP,
    per_worker_tests: int = PER_WORKER_TESTS,
    ram_per_worker_gb: float = RAM_PER_WORKER_GB,
) -> int:
    wanted = math.ceil(tests / per_worker_tests)
    ram = max(0.0, resources.ram_gb - resources.starting * ram_per_worker_gb)
    return max(1, min(resources.available_cpus, int(ram // ram_per_worker_gb), wanted, cap))


def pool_decision(
    tests: int,
    resources: Resources,
    *,
    cap: int = DEFAULT_CAP,
    per_worker_tests: int = PER_WORKER_TESTS,
    ram_per_worker_gb: float = RAM_PER_WORKER_GB,
) -> dict[str, int | float | str | None]:
    terms = {
        "fair share" if resources.fair_share == resources.available_cpus else "cpus": resources.available_cpus,
        "ram": int(max(0.0, resources.ram_gb - resources.starting * ram_per_worker_gb) // ram_per_worker_gb),
        "tests": math.ceil(tests / per_worker_tests),
        "cap": cap,
    }
    size = workers(tests, resources, cap=cap, per_worker_tests=per_worker_tests, ram_per_worker_gb=ram_per_worker_gb)
    held = next((name for name, value in terms.items() if max(1, value) == size), "floor")
    return {
        "workers": size,
        "tests": tests,
        "cores": resources.cpus,
        "load": resources.load,
        "source": resources.source,
        "busy": resources.load if resources.busy is None else resources.busy,
        "claimed": resources.claimed,
        "starting": resources.starting,
        "fair_share": resources.fair_share,
        "limited_by": held,
        "cpu_budget": resources.available_cpus,
        "ram_workers": terms["ram"],
        "test_workers": terms["tests"],
        "asked": min(terms["tests"], cap),
        "cap": cap,
    }


def limiter(
    tests: int,
    resources: Resources,
    *,
    cap: int = DEFAULT_CAP,
    per_worker_tests: int = PER_WORKER_TESTS,
    ram_per_worker_gb: float = RAM_PER_WORKER_GB,
) -> str:
    decision = pool_decision(tests, resources, cap=cap, per_worker_tests=per_worker_tests, ram_per_worker_gb=ram_per_worker_gb)
    cpu = "fair share" if resources.fair_share == resources.available_cpus else "cpus"
    busy = resources.load if resources.busy is None else resources.busy
    shown = f"{cpu} {decision['cpu_budget']}, ram {decision['ram_workers']}, tests {decision['test_workers']}, cap {cap}"
    return (
        f"pool: {decision['workers']} workers for {tests} tests ({shown}; cores {resources.cpus}, load {resources.load:.2f}; "
        f"source {resources.source}, busy {busy:.2f}, claimed {resources.claimed}; starting {resources.starting}; "
        f"available RAM {resources.ram_gb:.1f} GB; limited by {decision['limited_by']})"
    )


def too_wide(selected: int, total: int, *, share: float = WIDE_SHARE) -> bool:
    return total > 0 and selected / total > share
