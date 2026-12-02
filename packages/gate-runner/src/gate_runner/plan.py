"""Sizing a test run to its work: few tests run in one process, many spread over only as many workers as the box can afford."""

from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass

from stream_proc import capture

__all__ = ["Resources", "detect", "too_wide", "workers"]

PER_WORKER_TESTS = 150
RAM_PER_WORKER_GB = 0.5  # measured peak 0.21 GB a process in the heaviest suite; 2.0 starved a busy box of workers (shelf-nj4y)
DEFAULT_CAP = 8  # 7298 tests: 381 s at 4 workers, 216 s at 8 (shelf-a2kg); the gate lease already holds one test run per box
WIDE_SHARE = 0.5


@dataclass(frozen=True)
class Resources:
    """What this box can give one run."""

    cpus: int
    ram_gb: float


def detect() -> Resources:
    """The cores this process may use and the memory the box has free to give."""
    cpus = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1)
    return Resources(cpus=cpus, ram_gb=_free_gb())


def _free_gb() -> float:
    size = os.sysconf("SC_PAGE_SIZE")
    if "SC_AVPHYS_PAGES" in os.sysconf_names:
        return os.sysconf("SC_AVPHYS_PAGES") * size / 1024**3
    out = capture(["vm_stat"], timeout=10.0).text  # macOS has no SC_AVPHYS_PAGES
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
    """How many workers to run `tests` with; 1 means one process with no worker pool.

    The least of: the cores, the memory at `ram_per_worker_gb` each, one worker per `per_worker_tests` tests, and `cap`
    (a run must leave the box to the others). Never below 1.
    """
    wanted = math.ceil(tests / per_worker_tests)
    return max(1, min(resources.cpus, int(resources.ram_gb // ram_per_worker_gb), wanted, cap))


def limiter(
    tests: int,
    resources: Resources,
    *,
    cap: int = DEFAULT_CAP,
    per_worker_tests: int = PER_WORKER_TESTS,
    ram_per_worker_gb: float = RAM_PER_WORKER_GB,
) -> str:
    """The line a run records about its pool: the size, each term, and the term that set the size (shelf-r3xj)."""
    terms = {
        "cpus": resources.cpus,
        "ram": int(resources.ram_gb // ram_per_worker_gb),
        "tests": math.ceil(tests / per_worker_tests),
        "cap": cap,
    }
    size = workers(tests, resources, cap=cap, per_worker_tests=per_worker_tests, ram_per_worker_gb=ram_per_worker_gb)
    held = next((name for name, value in terms.items() if max(1, value) == size), "floor")
    shown = ", ".join(f"{name} {value}" for name, value in terms.items())
    return f"pool: {size} workers for {tests} tests ({shown}; free RAM {resources.ram_gb:.1f} GB; limited by {held})"


def too_wide(selected: int, total: int, *, share: float = WIDE_SHARE) -> bool:
    """Whether a selection is over `share` of everything: a sign the selector is reaching further than the change."""
    return total > 0 and selected / total > share
