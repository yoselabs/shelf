from __future__ import annotations

import importlib.util
import json
import math
import os
import resource
import subprocess
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from gate_runner_python.toolchain import argv

if importlib.util.find_spec("hypothesis"):
    from hypothesis import settings

if TYPE_CHECKING:
    from collections.abc import Generator


RETRY_PASSED = pytest.StashKey[set[str]]()
RETRY_ERROR = pytest.StashKey[bool]()
_COST = pytest.StashKey[float]()
_HYPOTHESIS_SETTINGS = "_hypothesis_internal_use_settings"


def budget_of(item: pytest.Item) -> float:
    return float(item.config.getini("test_budget_s") or math.inf)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addini("test_budget_s", "call-time CPU limit including subprocesses, in seconds; unset: no limit", default="")
    parser.addoption("--gate-budget-rerun", action="store_true", help="fail CPU overruns without another rerun")
    parser.addoption("--gate-budget-results", default=None, help="write isolated CPU rerun results")


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "slow(reason): seconds-long tests selected by the gate")
    config.pluginmanager.register(BudgetReruns(config), "gate-budget-reruns")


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
            "Make it faster."
        )
        if item.config.getoption("--gate-budget-rerun"):
            report.outcome = "failed"
            report.longrepr = message
        else:
            report.user_properties.append(("cpu_budget_overrun", message))
    return report


def _rerun_args(config: pytest.Config) -> list[str]:
    args: list[str] = []
    words = iter(config.invocation_params.args)
    paired = {
        "-n",
        "--numprocesses",
        "--dist",
        "--basetemp",
        "--gate-runner-progress",
        "--gate-runner-durations",
        "--gate-runner-outcomes",
        "--gate-runner-lanes",
    }
    for word in words:
        if word in paired:
            next(words, None)
        elif (
            word in config.args
            or word == "--gate-runner-skip-long"
            or word.startswith(
                (
                    "--numprocesses=",
                    "--dist=",
                    "--basetemp=",
                    "--gate-runner-progress=",
                    "--gate-runner-durations=",
                    "--gate-runner-outcomes=",
                    "--gate-runner-lanes=",
                    "-n",
                )
            )
        ):
            continue
        else:
            args.append(word)
    if config.pluginmanager.hasplugin("xdist") or config.pluginmanager.hasplugin("xdist.plugin"):
        args += ["-n", "0"]
    if config.pluginmanager.hasplugin("pytest_cov") or config.pluginmanager.hasplugin("cov"):
        args.append("--no-cov")
    return args


class BudgetReruns:
    def __init__(self, config: pytest.Config) -> None:
        self.config = config
        self.over: dict[str, pytest.TestReport] = {}
        self.failures: dict[str, str] = {}

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.failed:
            self.failures[report.nodeid] = str(report.longrepr)
        if any(name == "cpu_budget_overrun" for name, _ in report.user_properties):
            self.over[report.nodeid] = report

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        if hasattr(self.config, "workerinput"):
            return
        if self.config.getoption("--gate-budget-rerun"):
            if path := self.config.getoption("--gate-budget-results"):
                Path(path).write_text(json.dumps(self.failures), encoding="utf-8")
            return
        if not self.over:
            return
        reporter = self.config.pluginmanager.get_plugin("terminalreporter")
        if reporter is not None:
            reporter.write_line("Rerunning tests over the CPU limit alone, after all workers stopped")
        with tempfile.TemporaryDirectory(prefix="gate-budget-") as scratch:
            results = Path(scratch) / "results.json"
            done = subprocess.run(
                [
                    *argv("pytest", self.config.invocation_params.dir),
                    *_rerun_args(self.config),
                    "--maxfail=0",
                    "--tb=long",
                    f"--basetemp={scratch}/pytest",
                    "--gate-budget-rerun",
                    f"--gate-budget-results={results}",
                    *self.over,
                ],
                env={k: v for k, v in os.environ.items() if not k.startswith(("COVERAGE_", "COV_CORE_"))},
                cwd=self.config.invocation_params.dir,
                capture_output=True,
                text=True,
                check=False,
                timeout=900 * len(self.over),
            )
            failures = json.loads(results.read_text(encoding="utf-8")) if results.is_file() else {}
        if reporter is not None:
            reporter.write(done.stdout + done.stderr)
        if done.returncode == 0:
            self.config.stash[RETRY_PASSED] = set(self.over)
        if done.returncode:
            self.config.stash[RETRY_ERROR] = done.returncode != 1 or not failures
            session.exitstatus = pytest.ExitCode.TESTS_FAILED
            self._failed_reruns(failures, done.stdout + done.stderr)

    def _failed_reruns(self, failures: dict[str, str], output: str) -> None:
        reporter = self.config.pluginmanager.get_plugin("terminalreporter")
        for nodeid, report in self.over.items():
            if failures and nodeid not in failures:
                continue
            if reporter is not None and report in reporter.stats.get("passed", []):
                reporter.stats["passed"].remove(report)
            report.outcome = "failed"
            report.longrepr = failures.get(nodeid, "isolated CPU rerun failed: " + output)
            self.config.hook.pytest_runtest_logreport(report=report)
