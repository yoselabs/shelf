"""A pytest plugin: a test that costs more than the budget fails, unless it names its own larger budget.

The 2026-11-26 profile found a test of 41 s in a 224 s suite, and a 10 s test that was only the real `bd` starting a
server. Nothing said so: a slow test grew silently. Now each test has `BUDGET_S` seconds of call time. A test that
needs more is marked `@pytest.mark.slow(budget=<seconds>, reason="<why it cannot be faster>")`; the mark is the row,
it names the new ceiling, so a regression past it fails too. The budget measures the call phase only, not fixtures.

The cost is CPU time (this process, its threads and the child processes the test reaped), not the wall clock: on a loaded
machine the same test takes 3 s or 57 s of wall (2026-12-16: load 35, eight tests green alone failed one gate after another,
and a lock-starved test took 192 s against 0.5 s idle) while its CPU time stays put. A test that hangs is `pytest-timeout`'s.
"""

from __future__ import annotations

import math
import os
import resource
import time
from typing import TYPE_CHECKING

import pytest
from blueprint.concerns.python.pytest_temp import advice

if TYPE_CHECKING:
    from collections.abc import Generator

_COST = pytest.StashKey[float]()
BUDGET_S = 20.0  # the slowest unmarked test of the 2026-11-26 run took 12.5 s under the parallel run's load


def budget_of(item: pytest.Item) -> float:
    """Seconds of call time this test may take: its `slow` mark's `budget`, else the `test_budget_s` ini value."""
    mark = item.get_closest_marker("slow")
    if mark is not None and "budget" in mark.kwargs:
        return float(mark.kwargs["budget"])
    return float(item.config.getini("test_budget_s"))


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addini("test_budget_s", "default call-time budget of a test, in seconds", default=str(BUDGET_S))


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", "slow(budget, reason): this test needs more than the default call-time budget; `budget` is its own ceiling in seconds."
    )


def _cpu_seconds() -> float:
    """CPU seconds spent so far by this process (all threads) and by the children it has reaped."""
    children = resource.getrusage(resource.RUSAGE_CHILDREN)
    return time.process_time() + children.ru_utime + children.ru_stime


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item: pytest.Item) -> Generator[None, object, None]:
    start = _cpu_seconds()
    yield
    item.stash[_COST] = _cpu_seconds() - start


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> Generator[None, object, None]:
    outcome = yield
    report = outcome.get_result()  # type: ignore[attr-defined]
    if call.when != "call" or not report.passed:
        return
    budget = budget_of(item)
    cost = item.stash.get(_COST, report.duration)
    if cost > budget:
        report.outcome = "failed"
        bloat = advice(os.environ)
        hint = f" Also: {bloat}: pytest's session-start prune of it is slow." if bloat else ""
        report.longrepr = (
            f"over its time budget: {cost:.1f}s of CPU against {budget:.0f}s ({report.duration:.1f}s on the clock). "
            "Make it faster, or mark it "
            f'`@pytest.mark.slow(budget={math.ceil(cost * 2)}, reason="<why it cannot be faster>")`.{hint}'
        )
