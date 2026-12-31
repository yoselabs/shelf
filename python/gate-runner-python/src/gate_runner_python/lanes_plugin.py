from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from gate_runner.suite_results import not_judged

from gate_runner_python._toml import strs, table
from gate_runner_python.retry_state import RETRY_ERROR, RETRY_NOT_JUDGED, RETRY_PASSED, RETRY_RECOVERED, RETRY_UNFINISHED

if TYPE_CHECKING:
    from collections.abc import Generator

    from _pytest.config import Config
    from _pytest.config.argparsing import Parser

LANES = ("serial", "quarantine")
pytest_plugins = ["gate_runner_python.cli_budget"]


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_makereport(item: pytest.Item) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    report = yield
    if not report.failed:
        return report
    root = Path(item.config.option.basetemp or os.environ.get("PYTEST_DEBUG_TEMPROOT") or tempfile.gettempdir())
    while not root.exists():
        root = root.parent
    try:
        disk = os.statvfs(root)
    except OSError as error:
        report.sections.append(("temp disk probe unavailable", str(error)))
        return report
    free = ((disk.f_favail, disk.f_files), (disk.f_bavail, disk.f_blocks))
    enospc = "No space left on device" in report.longreprtext
    if any(total > 0 and (available * 100 < total or (enospc and available * 10 < total)) for available, total in free):
        reason = (
            f"{report.nodeid}: not judged: temp disk {root}; "
            f"free inodes {disk.f_favail}/{disk.f_files}; "
            f"free bytes {disk.f_bavail * disk.f_frsize}/{disk.f_blocks * disk.f_frsize}"
        )
        report.user_properties.append(("gate_temp_disk_full", reason))
        report.sections.append(("machine problem", reason))
    return report


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    for name, reason in report.user_properties:
        if name == "gate_temp_disk_full":
            not_judged(os.environ, str(reason))


def lane_of(item: pytest.Item) -> str:
    if item.get_closest_marker("quarantine"):
        return "quarantine"
    return "serial" if item.get_closest_marker("serial") else "parallel"


def pytest_addoption(parser: Parser) -> None:
    parser.addoption("--gate-runner-progress", default=None, help="JSON describing completed-suite reporting")
    parser.addoption("--gate-runner-lane", choices=("parallel", *LANES), default=None, help="run only this lane's tests")
    parser.addoption("--gate-runner-durations", default=None, metavar="PATH", help="write each test's seconds to this JSON file")
    parser.addoption("--gate-runner-outcomes", default=None, metavar="PATH", help="write which test files did not pass to this JSON file")
    parser.addoption(
        "--gate-runner-lanes", default=None, metavar="PATH", help="write the special lanes the collected tests use to this file"
    )


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: Config, items: list[pytest.Item]) -> None:
    lane = config.getoption("--gate-runner-lane")
    if path := config.getoption("--gate-runner-lanes"):
        seen = [name for name in LANES if any(lane_of(item) == name for item in items)]
        pending = set(LANES) if lane == "parallel" else ({"quarantine"} if lane == "serial" else set())
        deferred = sorted({str(item.path) for item in items if lane_of(item) in pending})
        remaining = [item.nodeid for item in items if lane is None or lane_of(item) in pending | {lane}]
        selected = [item.nodeid for item in items if lane is None or lane_of(item) == lane]
        Path(path).write_text(
            json.dumps({"lanes": seen, "deferred": deferred, "remaining": remaining, "selected": selected}), encoding="utf-8"
        )
    if lane:
        kept = [item for item in items if lane_of(item) == lane]
        dropped = [item for item in items if lane_of(item) != lane]
        if dropped:
            config.hook.pytest_deselected(items=dropped)
        items[:] = kept


class Durations:
    def __init__(self, path: str) -> None:
        self.path = Path(path)
        self.seconds: dict[str, float] = {}

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        self.seconds[report.nodeid] = self.seconds.get(report.nodeid, 0.0) + report.duration

    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        if not hasattr(session.config, "workerinput"):
            self.path.write_text(json.dumps(self.seconds), encoding="utf-8")


def _read_recorded_outcomes(path: Path) -> dict[str, object] | None:
    try:
        recorded = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    return table(json.loads(recorded))


class Outcomes:
    def __init__(self, config: Config, path: str) -> None:
        self.config = config
        self.root = config.rootpath
        self.path = Path(path)
        self.selected: set[str] = set()
        self.selected_files: set[str] = set()
        self.finished: set[str] = set()
        self.failed: set[str] = set()
        self.cpu_pending: set[str] = set()
        self.clean = True
        self.progress = table(json.loads(config.getoption("--gate-runner-progress") or "{}"))
        self.waiting: dict[str, set[str]] | None = None
        self.suites_of: dict[str, list[str]] = {}

    def _fail(self, nodeid: str) -> None:
        if nodeid:
            self.failed.add(nodeid)
        else:
            self.clean = False

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        if report.failed:
            self.clean = False
            self._fail(report.nodeid)

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.when == "teardown":
            self.finished.add(report.nodeid)
        if any(name == "gate_temp_disk_full" for name, _ in report.user_properties):
            self.clean = False
            self.failed.discard(report.nodeid)
            return
        if any(name == "cpu_budget_overrun" for name, _ in report.user_properties):
            self.cpu_pending.add(report.nodeid)
        if any(name == "gate_unfinished" for name, _ in report.user_properties):
            self.cpu_pending.add(report.nodeid)
        if report.failed:
            self._fail(report.nodeid)
        if report.when == "teardown" and not hasattr(self.config, "workerinput"):
            self._progress(report.nodeid)

    def _progress(self, nodeid: str) -> None:
        if not self.progress or not self.clean:
            return
        if self.waiting is None:
            self.waiting = self._waiting()
        for name in self.suites_of.get(nodeid.partition("::")[0], ()):
            if (pending := self.waiting.get(name)) is None:
                continue
            pending.discard(nodeid)
            if nodeid in self.failed:
                del self.waiting[name]
            elif not pending and not any(
                (self.root / test.partition("::")[0]).is_relative_to(Path(str(table(self.progress.get("suites"))[name])))
                for test in self.cpu_pending
            ):
                with Path(str(self.progress["passed"])).open("a", encoding="utf-8") as output:
                    output.write(f"{name}\n")
                del self.waiting[name]

    def _waiting(self) -> dict[str, set[str]]:
        manifest = table(json.loads(Path(self.config.getoption("--gate-runner-lanes")).read_text(encoding="utf-8")))
        blocked = list(strs(self.progress.get("blocked")))
        blocked += [str(self.root / test.partition("::")[0]) for test in self.failed]
        files: dict[str, set[str]] = {}
        for test in strs(manifest.get("remaining")):
            files.setdefault(test.partition("::")[0], set()).add(test)
        waiting: dict[str, set[str]] = {}
        for name, path in table(self.progress.get("suites")).items():
            suite = Path(str(path))
            if any(Path(found).is_relative_to(suite) or suite.is_relative_to(Path(found)) for found in blocked):
                continue
            for file, tests in files.items():
                if (self.root / file).is_relative_to(suite):
                    waiting.setdefault(name, set()).update(tests)
                    self.suites_of.setdefault(file, []).append(name)
        return waiting

    @pytest.hookimpl(optionalhook=True)
    def pytest_xdist_node_collection_finished(self, ids: list[str]) -> None:
        self.selected.update(ids)

    @pytest.hookimpl(optionalhook=True)
    def pytest_testnodedown(self, node: object) -> None:
        self.selected_files.update(strs(table(getattr(node, "workeroutput", None)).get("gate_runner_selected_files")))

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_sessionfinish(self, session: pytest.Session) -> Generator[None, object, None]:
        if hasattr(session.config, "workerinput"):
            table(getattr(session.config, "workeroutput", None))["gate_runner_selected_files"] = sorted(
                {str(item.path) for item in session.items}
            )
        yield
        if hasattr(session.config, "workerinput"):
            return
        self.selected_files.update(str(item.path) for item in session.items)
        if self.config.stash.get(RETRY_ERROR, False):
            self.clean = False
        resolved: set[str] = self.config.stash.get(RETRY_PASSED, set[str]())
        not_judged: set[str] = self.config.stash.get(RETRY_NOT_JUDGED, set[str]())
        self.failed.difference_update(resolved | not_judged)
        self.finished.update(resolved)
        self.cpu_pending.difference_update(resolved)
        for nodeid in resolved:
            if isinstance(nodeid, str):
                self._progress(nodeid)
        self.selected.update(item.nodeid for item in session.items)
        bad = self.failed | (self.selected - self.finished) | not_judged
        files = sorted({str(self.root / nodeid.split("::")[0]) for nodeid in bad})
        self.path.write_text(
            json.dumps(
                {
                    "clean": self.clean,
                    "bad": files,
                    "selected": len(self.selected),
                    "selected_files": sorted(self.selected_files),
                    "complete": not (self.selected - self.finished),
                    "collect_only": self.config.getoption("collectonly"),
                    "failed": sorted(self.failed),
                    "not_judged": sorted(not_judged),
                    "unfinished": sorted(self.config.stash.get(RETRY_UNFINISHED, set())),
                    "recovered": sorted(self.config.stash.get(RETRY_RECOVERED, set())),
                    "maxfail": bool(session.config.option.maxfail and session.testsfailed >= session.config.option.maxfail),
                }
            ),
            encoding="utf-8",
        )

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_unconfigure(self, config: Config) -> Generator[None, object, None]:
        yield
        if hasattr(config, "workerinput"):
            return
        outcomes = _read_recorded_outcomes(self.path)
        if outcomes is None:
            return
        outcomes["closed"] = True
        self.path.write_text(json.dumps(outcomes), encoding="utf-8")


def pytest_configure(config: Config) -> None:
    if outcomes := config.getoption("--gate-runner-outcomes"):
        config.pluginmanager.register(Outcomes(config, outcomes), "gate-runner-outcomes")
    if path := config.getoption("--gate-runner-durations"):
        config.pluginmanager.register(Durations(path), "gate-runner-durations")
