from __future__ import annotations

import importlib.util
import json
import math
import os
import resource
import subprocess
import time
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import pytest
from child_env import build_env
from gate_runner.machine_load import QuietMachine
from gate_runner.suite_results import not_judged

from gate_runner_python.budget_recovery import cpu_note, cpu_only, isolated_args, over_ceiling, rerun_test
from gate_runner_python.retry_state import RETRY_ERROR, RETRY_NOT_JUDGED, RETRY_PASSED, RETRY_RECOVERED, RETRY_UNFINISHED
from gate_runner_python.toolchain import argv

if importlib.util.find_spec("hypothesis"):
    from hypothesis import settings

if TYPE_CHECKING:
    from collections.abc import Callable, Generator


_COST = pytest.StashKey[float]()
_HYPOTHESIS_SETTINGS = "_hypothesis_internal_use_settings"


class TerminalOutput(Protocol):
    def write_line(self, line: str) -> None: ...

    def write_sep(self, separator: str, title: str) -> None: ...


def budget_of(item: pytest.Item) -> float:
    return float(item.config.getini("test_budget_s") or math.inf)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addini("test_budget_s", "call-time CPU limit including subprocesses, in seconds; unset: no limit", default="")
    parser.addoption("--gate-budget-rerun", action="store_true", help="fail CPU overruns without another rerun")
    parser.addoption("--gate-budget-results", default=None, help="write isolated CPU rerun results")


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "slow: legacy duration label; no selection or CPU limit effect")
    config.addinivalue_line("markers", "long: legacy duration label; no selection or CPU limit effect")
    config.pluginmanager.register(BudgetReruns(config), "gate-budget-reruns")


def _cpu_seconds() -> float:
    children = resource.getrusage(resource.RUSAGE_CHILDREN)
    return time.process_time() + children.ru_utime + children.ru_stime


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_runtest_call(item: pytest.Item) -> Generator[None, object, None]:
    reruns = item.config.pluginmanager.get_plugin("gate-budget-reruns")
    if not isinstance(reruns, BudgetReruns):
        message = "CPU budget plugin is not configured"
        raise TypeError(message)
    test = getattr(item, "obj", None)
    current = getattr(test, _HYPOTHESIS_SETTINGS, None)
    if current is not None and os.environ.get("GATE_TEST_BUDGET") != "strict" and isinstance(current, settings):
        setattr(test, _HYPOTHESIS_SETTINGS, settings(parent=current, deadline=None))
    start = reruns.cpu_seconds()
    try:
        yield
    finally:
        item.stash[_COST] = reruns.cpu_seconds() - start
        if current is not None:
            setattr(test, _HYPOTHESIS_SETTINGS, current)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    report = yield
    if call.excinfo is not None and any(
        entry.frame.f_globals.get("__name__") == "pytest_timeout" and entry.name == "timeout_sigalrm" for entry in call.excinfo.traceback
    ):
        report.user_properties.append(("gate_unfinished", "timeout"))
    if call.when != "call" or not report.passed:
        return report
    budget = budget_of(item)
    cost = item.stash.get(_COST, report.duration)
    if cost > budget:
        report.user_properties.append(("cpu_budget_cost", (cost, budget)))
        message = (
            f"{item.nodeid}: over its time budget: {cost:.1f}s of CPU against {budget:g}s ({report.duration:.1f}s on the clock). "
            "Make it faster."
        )
        if item.config.getoption("--gate-budget-rerun"):
            report.outcome = "failed"
            report.longrepr = message
            report.user_properties.append(("cpu_budget_failure", message))
        else:
            report.user_properties.append(("cpu_budget_overrun", message))
    return report


def _rerun_args(config: pytest.Config) -> list[str]:
    args = isolated_args(config.invocation_params.args, config.args)
    if config.pluginmanager.hasplugin("xdist") or config.pluginmanager.hasplugin("xdist.plugin"):
        args += ["-n", "0"]
    if config.pluginmanager.hasplugin("pytest_cov") or config.pluginmanager.hasplugin("cov"):
        args.append("--no-cov")
    return args


def _cost(value: object) -> tuple[float, float] | None:
    if not isinstance(value, list | tuple):
        return None
    entries: list[object] | tuple[object, ...] = value
    numbers = [float(entry) for entry in entries if isinstance(entry, int | float)]
    match numbers:
        case [cost, limit]:
            return cost, limit
    return None


class BudgetReruns:
    def __init__(
        self,
        config: pytest.Config,
        *,
        machine: QuietMachine | None = None,
        execute: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
        cpu_seconds: Callable[[], float] = _cpu_seconds,
    ) -> None:
        self.config = config
        self.machine = machine if machine is not None else QuietMachine()
        self.execute = execute
        self.cpu_seconds = cpu_seconds
        self.over: dict[str, pytest.TestReport] = {}
        self.failures: dict[str, str] = {}
        self.budget_failures: set[str] = set()
        self.other_failures: set[str] = set()
        self.unfinished: dict[str, pytest.TestReport] = {}
        self.active: set[str] = set()
        self.finished: set[str] = set()
        self.selected: set[str] = set()
        self.ran: set[str] = set()
        self.collect_failed: set[str] = set()
        self.costs: dict[str, tuple[float, float]] = {}

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        self.selected.update(item.nodeid for item in session.items)

    @pytest.hookimpl(optionalhook=True)
    def pytest_xdist_node_collection_finished(self, ids: list[str]) -> None:
        self.selected.update(ids)

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        if report.failed:
            self.collect_failed.add(report.nodeid or "<session>")
            self._checkpoint()

    def pytest_runtest_logstart(self, nodeid: str) -> None:
        self.active.add(nodeid)
        self._checkpoint()

    def pytest_runtest_logfinish(self, nodeid: str) -> None:
        self.active.discard(nodeid)
        self.finished.add(nodeid)
        self._checkpoint()

    def _checkpoint(self) -> None:
        if not hasattr(self.config, "workerinput") and (path := self.config.getoption("--gate-budget-results")):
            target = Path(path + ".active")
            partial = target.with_name(target.name + ".tmp")
            partial.write_text(
                json.dumps(
                    {
                        "active": sorted(self.active),
                        "finished": sorted(self.finished),
                        "failed": {node: failure for node, failure in self.failures.items() if node in self.other_failures},
                        "pending": sorted(self.over.keys() | self.unfinished.keys()),
                        "collect_failed": sorted(self.collect_failed),
                    }
                ),
                encoding="utf-8",
            )
            partial.replace(target)

    @pytest.hookimpl(optionalhook=True)
    def pytest_handlecrashitem(self, report: pytest.TestReport) -> None:
        report.user_properties.append(("gate_unfinished", "worker crashed"))

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        for name, value in report.user_properties:
            if name == "cpu_budget_cost" and (cost := _cost(value)) is not None:
                self.costs[report.nodeid] = cost
        if report.when == "call" and report.passed:
            self.ran.add(report.nodeid)
        if report.failed:
            self.failures[report.nodeid] = str(report.longrepr)
            if any(name == "gate_unfinished" for name, _ in report.user_properties):
                self.unfinished[report.nodeid] = report
            elif any(name == "cpu_budget_failure" for name, _ in report.user_properties):
                self.budget_failures.add(report.nodeid)
            else:
                self.other_failures.add(report.nodeid)
        if any(name == "cpu_budget_overrun" for name, _ in report.user_properties):
            self.over[report.nodeid] = report
        self._checkpoint()

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        if hasattr(self.config, "workerinput"):
            return
        if self.config.getoption("--gate-budget-rerun"):
            self._write_results()
            return
        self.over = {node: report for node, report in self.over.items() if node not in self.other_failures}
        self.unfinished = {node: report for node, report in self.unfinished.items() if node not in self.other_failures}
        if not self.over and not self.unfinished:
            return
        self._say("Rerunning tests over the CPU limit or unfinished under load alone, after all workers stopped")
        if self.unfinished and self.machine.sample(self._say):
            self._retry_unfinished(session)
        self.machine.wait(self._say)
        for nodeid in self.over:
            self._judge(session, nodeid)
        self._record_pending()

    def _record_pending(self) -> None:
        unfinished = self.config.stash.get(RETRY_UNFINISHED, set[str]())
        for nodeid in sorted(self.config.stash.get(RETRY_NOT_JUDGED, set[str]())):
            reason = "not judged, machine overloaded, run again" if nodeid in unfinished else "not judged: machine overloaded"
            if nodeid not in unfinished and nodeid in self.costs:
                reason += f"; {cpu_note(self.costs[nodeid])}"
            not_judged(os.environ, f"{nodeid}: {reason}")

    def _write_results(self) -> None:
        if path := self.config.getoption("--gate-budget-results"):
            Path(path).write_text(
                json.dumps(
                    {
                        "failures": self.failures,
                        "budget": sorted(self.budget_failures - self.other_failures),
                        "unfinished": sorted(self.unfinished),
                        "other": sorted(self.other_failures),
                        "ran": sorted(self.ran),
                        "cpu": self.costs,
                    }
                ),
                encoding="utf-8",
            )

    def _retry_unfinished(self, session: pytest.Session) -> None:
        reporter = self.config.pluginmanager.get_plugin("terminalreporter")
        for nodeid, report in self.unfinished.items():
            if nodeid in self.other_failures:
                continue
            self.over[nodeid] = report
            self.failures.pop(nodeid, None)
            session.testsfailed -= 1
            if reporter is not None:
                for reports in reporter.stats.values():
                    if report in reports:
                        reports.remove(report)
        if not session.testsfailed and session.exitstatus == pytest.ExitCode.TESTS_FAILED and self._every_test_ran():
            session.exitstatus = pytest.ExitCode.OK

    def _every_test_ran(self) -> bool:
        cut = self.selected - self.finished - self.unfinished.keys()
        return bool(self.selected) and not cut and not self.collect_failed

    def _say(self, message: str) -> None:
        reporter = self.config.pluginmanager.get_plugin("terminalreporter")
        if reporter is not None:
            reporter.write_line(message)

    def pytest_terminal_summary(self, terminalreporter: TerminalOutput) -> None:
        pending = self.config.stash.get(RETRY_NOT_JUDGED, set())
        if pending:
            terminalreporter.write_sep("=", "not judged: machine overloaded")
            for nodeid in sorted(pending):
                suffix = ", run again" if nodeid in self.config.stash.get(RETRY_UNFINISHED, set()) else ""
                reason = f"{nodeid}: not judged, machine overloaded{suffix}" if suffix else f"{nodeid}: not judged: machine overloaded"
                if not suffix and nodeid in self.costs:
                    reason += f"; {cpu_note(self.costs[nodeid])}"
                terminalreporter.write_line(reason)

    def _rerun(self, nodeid: str) -> tuple[subprocess.CompletedProcess[str], dict[str, str], set[str], tuple[float, float] | None]:
        return rerun_test(
            nodeid,
            [*argv("pytest", self.config.invocation_params.dir), *_rerun_args(self.config)],
            cwd=self.config.invocation_params.dir,
            execute=self.execute,
            env=build_env(os.environ, allow=tuple(os.environ)),
        )

    def _judge(self, session: pytest.Session, nodeid: str) -> None:
        start = self.machine.begin(self._say)
        done, failures, budget, cost = self._rerun(nodeid)
        loaded = self.machine.finish(start, self._say)
        if "gate_unfinished" in budget and loaded:
            self.config.stash.setdefault(RETRY_UNFINISHED, set()).add(nodeid)
            self.config.stash.setdefault(RETRY_NOT_JUDGED, set()).add(nodeid)
            session.exitstatus = pytest.ExitCode.TESTS_FAILED
            self._say(f"{nodeid}: not judged, machine overloaded, run again")
            self._remove_pass(nodeid)
            return
        if cpu_only(done, failures, budget, nodeid):
            if over_ceiling(cost):
                failures[nodeid] += "; over twice the limit"
            elif loaded and cost is not None:
                self.costs[nodeid] = cost
                self._unjudged_cpu(nodeid)
                return
        if "gate_unfinished" in budget:
            self.config.stash[RETRY_ERROR] = True
        self._say(done.stdout + done.stderr)
        if done.returncode == 0:
            self._passed_rerun(nodeid)
        if done.returncode:
            self._failure(session, nodeid, done, failures)

    def _failure(self, session: pytest.Session, nodeid: str, done: subprocess.CompletedProcess[str], failures: dict[str, str]) -> None:
        self.config.stash[RETRY_ERROR] = self.config.stash.get(RETRY_ERROR, False) or done.returncode != 1 or not failures
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
        self._failed_reruns(failures, done.stdout + done.stderr, nodeid)

    def _unjudged_cpu(self, nodeid: str) -> None:
        self.config.stash.setdefault(RETRY_NOT_JUDGED, set()).add(nodeid)
        self._remove_pass(nodeid)
        reporter = self.config.pluginmanager.get_plugin("terminalreporter")
        if reporter is not None:
            reporter.stats.setdefault("not judged", []).append(self.over[nodeid])

    def _passed_rerun(self, nodeid: str) -> None:
        self.config.stash.setdefault(RETRY_PASSED, set()).add(nodeid)
        if nodeid in self.unfinished:
            self.config.stash.setdefault(RETRY_RECOVERED, set()).add(nodeid)
            report = self.over[nodeid]
            report.outcome = "passed"
            report.longrepr = None
            reporter = self.config.pluginmanager.get_plugin("terminalreporter")
            if reporter is not None:
                reporter.stats.setdefault("passed", []).append(report)

    def _failed_reruns(self, failures: dict[str, str], output: str, nodeid: str) -> None:
        report = self.over[nodeid]
        self._remove_pass(nodeid)
        report.outcome = "failed"
        report.longrepr = failures.get(nodeid, "isolated CPU rerun failed: " + output)
        self.config.hook.pytest_runtest_logreport(report=report)

    def _remove_pass(self, nodeid: str) -> None:
        reporter = self.config.pluginmanager.get_plugin("terminalreporter")
        if reporter is not None and self.over[nodeid] in reporter.stats.get("passed", []):
            reporter.stats["passed"].remove(self.over[nodeid])
