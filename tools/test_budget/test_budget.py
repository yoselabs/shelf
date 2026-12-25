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
BUDGET_S = 20.0


def budget_of(item: pytest.Item) -> float:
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
