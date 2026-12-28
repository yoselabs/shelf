from __future__ import annotations

import importlib.util
import math
import os
import resource
import time
from typing import TYPE_CHECKING

import pytest

if importlib.util.find_spec("hypothesis"):
    from hypothesis import settings

if TYPE_CHECKING:
    from collections.abc import Generator

    from _pytest.terminal import TerminalReporter

_COST = pytest.StashKey[float]()
_HYPOTHESIS_SETTINGS = "_hypothesis_internal_use_settings"


def budget_of(item: pytest.Item) -> float:
    mark = item.get_closest_marker("slow")
    if mark is not None and "budget" in mark.kwargs:
        return float(mark.kwargs["budget"])
    return float(item.config.getini("test_budget_s") or math.inf)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addini("test_budget_s", "call-time CPU budget of a test, in seconds; unset: no budget", default="")


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", "slow(budget, reason): this test needs more than the default call-time budget; `budget` is its own ceiling in seconds."
    )


def _cpu_seconds() -> float:
    children = resource.getrusage(resource.RUSAGE_CHILDREN)
    return time.process_time() + children.ru_utime + children.ru_stime


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_runtest_call(item: pytest.Item) -> Generator[None, object, None]:
    test = getattr(item, "obj", None)
    current = getattr(test, _HYPOTHESIS_SETTINGS, None)
    if current is not None and os.environ.get("GATE_TEST_BUDGET") != "strict" and isinstance(current, settings):
        setattr(test, _HYPOTHESIS_SETTINGS, settings(parent=current, deadline=None))
    start = _cpu_seconds()
    try:
        yield
    finally:
        item.stash[_COST] = _cpu_seconds() - start
        if current is not None:
            setattr(test, _HYPOTHESIS_SETTINGS, current)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    report = yield
    if call.when != "call" or not report.passed:
        return report
    budget = budget_of(item)
    cost = item.stash.get(_COST, report.duration)
    if cost > budget:
        message = (
            f"{item.nodeid}: over its time budget: {cost:.1f}s of CPU against {budget:g}s ({report.duration:.1f}s on the clock). "
            "Make it faster, or mark it "
            f'`@pytest.mark.slow(budget={math.ceil(cost * 2)}, reason="<why it cannot be faster>")`.'
        )
        if os.environ.get("GATE_TEST_BUDGET") == "strict":
            report.outcome = "failed"
            report.longrepr = message
        else:
            report.user_properties.append(("cpu_budget_warning", message))
    return report


def pytest_terminal_summary(terminalreporter: TerminalReporter) -> None:
    messages = [
        message
        for report in terminalreporter.stats.get("passed", [])
        for name, message in report.user_properties
        if name == "cpu_budget_warning"
    ]
    if messages:
        terminalreporter.section("CPU time budget warnings", yellow=True)
        for message in messages:
            terminalreporter.write_line(f"WARNING: {message}", yellow=True)
