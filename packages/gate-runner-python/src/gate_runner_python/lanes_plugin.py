from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from _pytest.config import Config
    from _pytest.config.argparsing import Parser

LANES = ("serial", "quarantine")
pytest_plugins = ["gate_runner_python.cli_budget"]


def lane_of(item: pytest.Item) -> str:
    if item.get_closest_marker("quarantine"):
        return "quarantine"
    return "serial" if item.get_closest_marker("serial") else "parallel"


def pytest_addoption(parser: Parser) -> None:
    parser.addoption("--gate-runner-skip-long", action="store_true", help="deselect long tests independently of the mark expression")
    parser.addoption("--gate-runner-lane", choices=("parallel", *LANES), default=None, help="run only this lane's tests")
    parser.addoption("--gate-runner-durations", default=None, metavar="PATH", help="write each test's seconds to this JSON file")
    parser.addoption("--gate-runner-outcomes", default=None, metavar="PATH", help="write which test files did not pass to this JSON file")
    parser.addoption(
        "--gate-runner-lanes", default=None, metavar="PATH", help="write the special lanes the collected tests use to this file"
    )


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: Config, items: list[pytest.Item]) -> None:
    if config.getoption("--gate-runner-skip-long"):
        dropped = [item for item in items if item.get_closest_marker("long")]
        if dropped:
            config.hook.pytest_deselected(items=dropped)
            items[:] = [item for item in items if not item.get_closest_marker("long")]
    if path := config.getoption("--gate-runner-lanes"):
        seen = [name for name in LANES if any(lane_of(item) == name for item in items)]
        Path(path).write_text(json.dumps(seen), encoding="utf-8")
    lane = config.getoption("--gate-runner-lane")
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


class Outcomes:
    def __init__(self, config: Config, path: str) -> None:
        self.root = config.rootpath
        self.path = Path(path)
        self.selected: set[str] = set()
        self.finished: set[str] = set()
        self.failed: set[str] = set()
        self.clean = True

    def _fail(self, nodeid: str) -> None:
        if nodeid:
            self.failed.add(nodeid)
        else:
            self.clean = False

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        if report.failed:
            self._fail(report.nodeid)

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.when == "teardown":
            self.finished.add(report.nodeid)
            if report.failed:
                self.clean = False
        if report.failed:
            self._fail(report.nodeid)

    @pytest.hookimpl(optionalhook=True)
    def pytest_xdist_node_collection_finished(self, ids: list[str]) -> None:
        self.selected.update(ids)

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        if hasattr(session.config, "workerinput"):
            return
        self.selected.update(item.nodeid for item in session.items)
        bad = self.failed | (self.selected - self.finished)
        files = sorted({str(self.root / nodeid.split("::")[0]) for nodeid in bad})
        self.path.write_text(json.dumps({"clean": self.clean, "bad": files, "selected": len(self.selected)}), encoding="utf-8")


def pytest_configure(config: Config) -> None:
    if outcomes := config.getoption("--gate-runner-outcomes"):
        config.pluginmanager.register(Outcomes(config, outcomes), "gate-runner-outcomes")
    if path := config.getoption("--gate-runner-durations"):
        config.pluginmanager.register(Durations(path), "gate-runner-durations")
