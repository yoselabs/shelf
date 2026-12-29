from __future__ import annotations

import json
import os
import re
from enum import StrEnum
from pathlib import Path
from typing import Final
from xml.etree import ElementTree as ET

__all__ = ["PROBE_DIR_ENV", "PROBE_PLUGIN", "PROBE_ROOT_ENV", "Outcome", "Tests", "collect", "from_output"]

PROBE_DIR_ENV: Final = "TEST_RESULTS_PROBE_DIR"
PROBE_ROOT_ENV: Final = "TEST_RESULTS_PROBE_ROOT"


class Outcome(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"


type Tests = dict[str, tuple[Outcome, float]]

_RANK: Final = {Outcome.FAILED: 3, Outcome.PASSED: 2, Outcome.SKIPPED: 1}
_SKIP_DIRS: Final = {".git", "node_modules", ".venv", "venv", ".tox", "__pycache__", ".mypy_cache", ".ruff_cache", ".cache"}
_CARGO: Final = re.compile(r"^test (.+?) \.\.\. (ok|FAILED|ignored)\b")
_CARGO_OUTCOME: Final = {"ok": Outcome.PASSED, "FAILED": Outcome.FAILED, "ignored": Outcome.SKIPPED}
_TAP: Final = re.compile(r"^(not ok|ok) \d+(?: -)? ?(.*)$")
_GO_STATUS: Final = {"pass": Outcome.PASSED, "fail": Outcome.FAILED, "skip": Outcome.SKIPPED}
_JEST_STATUS: Final = {
    "passed": Outcome.PASSED,
    "failed": Outcome.FAILED,
    "pending": Outcome.SKIPPED,
    "skipped": Outcome.SKIPPED,
    "todo": Outcome.SKIPPED,
}
_PACKAGE_SUFFIX: Final = " (package)"

PROBE_PLUGIN: Final = f"""\
import json
import os


class _Probe:
    def __init__(self, config):
        root = os.environ.get("{PROBE_ROOT_ENV}", "")
        rel = os.path.relpath(os.path.realpath(str(config.rootpath)), os.path.realpath(root)) if root else "."
        if rel.startswith(".."):
            raise OSError("a pytest run outside the checkout: not this repository's tests")
        self.prefix = "" if rel == "." else rel + "/"
        self.file = open(os.path.join(os.environ["{PROBE_DIR_ENV}"], "probe-%d.jsonl" % os.getpid()), "a", encoding="utf-8")

    def _write(self, nodeid, outcome, seconds):
        self.file.write(json.dumps({{"id": self.prefix + nodeid, "outcome": outcome, "seconds": seconds}}) + "\\n")
        self.file.flush()

    def pytest_runtest_logreport(self, report):
        if report.when == "call" or report.outcome != "passed":
            self._write(report.nodeid, report.outcome, getattr(report, "duration", 0.0))

    def pytest_collectreport(self, report):
        if report.failed:
            self._write(report.nodeid or "collection", "failed", 0.0)


def pytest_configure(config):
    if os.environ.get("{PROBE_DIR_ENV}") and not hasattr(config, "workerinput"):
        try:
            config.pluginmanager.register(_Probe(config), "test-results-probe-writer")
        except OSError:
            pass
"""


def _add(tests: Tests, name: str, outcome: Outcome, seconds: float = 0.0) -> None:
    old = tests.get(name)
    if old is None or _RANK[outcome] > _RANK[old[0]]:
        tests[name] = (outcome, max(seconds, old[1] if old else 0.0))
    elif seconds > old[1]:
        tests[name] = (old[0], seconds)


def _number(value: object) -> float:
    try:
        return float(str(value))
    except ValueError:
        return 0.0


def _json(text: str) -> object:
    try:
        return json.JSONDecoder().decode(text)
    except ValueError:
        return None


def _table(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    table: dict[object, object] = value
    return {str(key): item for key, item in table.items()}


def _tables(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    items: list[object] = value
    return [_table(item) for item in items if isinstance(item, dict)]


def _read_lines(file: Path) -> list[str]:
    return file.read_text(encoding="utf-8", errors="replace").splitlines()  # lossy-ok: parse


def _probe(probe_dir: Path) -> Tests:
    tests: Tests = {}
    for file in sorted(probe_dir.glob("probe-*.jsonl")):
        for line in _read_lines(file):
            row = _table(_json(line))
            if row.get("outcome") in _RANK:
                _add(tests, str(row.get("id")), Outcome(str(row.get("outcome"))), _number(row.get("seconds", 0)))
    return tests


def _junit_file(file: Path, tests: Tests) -> None:
    try:
        root = ET.ElementTree(file=file).getroot()
    except (ET.ParseError, OSError):
        return
    if root is None:
        return
    for case in root.iter("testcase"):
        name = "::".join(part for part in (case.get("classname", ""), case.get("name", "")) if part)
        children = {child.tag for child in case}
        if children & {"failure", "error"}:
            outcome = Outcome.FAILED
        elif "skipped" in children:
            outcome = Outcome.SKIPPED
        else:
            outcome = Outcome.PASSED
        _add(tests, name, outcome, _number(case.get("time", "0")))


def _is_report(folder: str, name: str) -> bool:
    if not name.endswith(".xml"):
        return False
    return "surefire-reports" in folder or "test-results" in folder or name.startswith("TEST-") or name in {"junit.xml", "report.xml"}


def _junit(work: Path, probe_dir: Path, since: float) -> Tests:
    tests: Tests = {}
    for file in sorted(probe_dir.glob("*.xml")):
        _junit_file(file, tests)
    for folder, dirs, files in os.walk(work):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS)
        for name in sorted(files):
            path = Path(folder) / name
            if _is_report(folder, name) and path.stat().st_mtime >= since:
                _junit_file(path, tests)
    return tests


def _jest_suite(suite: dict[str, object], tests: Tests) -> None:
    where = Path(str(suite.get("name", ""))).name
    cases = suite.get("assertionResults", [])
    for case in _tables(cases):
        status = _JEST_STATUS.get(str(case.get("status")))
        if status is not None:
            _add(tests, f"{where}::{case.get('fullName')}", status, _number(case.get("duration") or 0) / 1000)
    if suite.get("status") == "failed" and not cases:
        _add(tests, f"{where}::(suite failed to run)", Outcome.FAILED)


def _jest(probe_dir: Path) -> Tests:
    tests: Tests = {}
    for file in sorted(probe_dir.glob("jest-*.json")):
        report = _table(_json(file.read_text(encoding="utf-8", errors="replace")))  # lossy-ok: parse
        for suite in _tables(report.get("testResults", [])):
            _jest_suite(suite, tests)
    return tests


def _go_line(line: str, tests: Tests) -> None:
    event = _table(_json(line))
    if str(event.get("Action")) not in _GO_STATUS:
        return
    package, test = str(event.get("Package", "")), event.get("Test")
    outcome = _GO_STATUS[str(event.get("Action"))]
    if test:
        _add(tests, f"{package}.{test}", outcome, _number(event.get("Elapsed", 0)))
    elif outcome is Outcome.FAILED:
        _add(tests, f"{package}{_PACKAGE_SUFFIX}", Outcome.FAILED)


def _tap_line(line: str, tests: Tests) -> bool:
    tap = _TAP.match(line)
    if tap is None:
        return False
    lowered = line.lower()
    if "# skip" in lowered or "# todo" in lowered:
        outcome = Outcome.SKIPPED
    elif tap.group(1) == "not ok":
        outcome = Outcome.FAILED
    else:
        outcome = Outcome.PASSED
    _add(tests, tap.group(2).split(" # ")[0] or line, outcome)
    return True


def from_output(text: str) -> Tests:
    tests: Tests = {}
    for line in text.splitlines():
        cargo = _CARGO.match(line)
        if line.startswith('{"') and '"Action"' in line:
            _go_line(line, tests)
        elif cargo:
            _add(tests, cargo.group(1), _CARGO_OUTCOME[cargo.group(2)])
        else:
            _tap_line(line, tests)
    for name in [name for name in tests if name.endswith(_PACKAGE_SUFFIX)]:
        package = name.removesuffix(_PACKAGE_SUFFIX)
        if any(other.startswith(f"{package}.") and outcome is Outcome.FAILED for other, (outcome, _) in tests.items()):
            del tests[name]
    return tests


def collect(work: Path, probe_dir: Path, output: str, since: float) -> Tests:
    tests = _probe(probe_dir)
    if not tests:
        tests = _junit(work, probe_dir, since)
        for name, (outcome, seconds) in _jest(probe_dir).items():
            _add(tests, name, outcome, seconds)
    if not tests:
        tests = from_output(output)
    for file in sorted(probe_dir.iterdir()):
        if file.is_file():
            file.unlink()
    return tests
