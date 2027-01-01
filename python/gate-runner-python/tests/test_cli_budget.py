from __future__ import annotations

import io
import json
import os
import signal
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from gate_runner import Receipts
from gate_runner.cli import main as gate_main
from gate_runner.cpu_activity import CpuActivity
from gate_runner.machine_load import QuietMachine
from gate_runner_python.cli_budget import BudgetReruns
from gate_runner_python.lanes_plugin import Outcomes
from gate_runner_python.retry_state import RETRY_NOT_JUDGED, RETRY_PASSED, RETRY_RECOVERED, RETRY_UNFINISHED
from gate_runner_python.stages import run_tests

if TYPE_CHECKING:
    from collections.abc import Callable

    from gate_runner_python.stages import Outcome

pytestmark = pytest.mark.usefixtures("_budget_environment")


@dataclass
class TerminalLines:
    lines: list[str] = field(default_factory=list)

    def write_line(self, line: str) -> None:
        self.lines.append(line)

    def write_sep(self, separator: str, title: str) -> None:
        self.lines.append(f"{separator} {title}")


_COSTLY = "test_subject.py::test_costly"


def _machine(*, start: bool | None, end: bool | None, finished: list[bool]) -> QuietMachine:
    def now() -> bool:
        value = end if finished[0] else start
        if value is None:
            message = "unavailable"
            raise OSError(message)
        return value

    def read() -> CpuActivity:
        now()
        return CpuActivity(40.0 if finished[0] and (start or end) else 0.0, 10.0 if finished[0] else 0.0, 0.0, 4)

    return QuietMachine(now, lambda _seconds: None, iter([0.0, 31.0]).__next__, read=read)


@pytest.mark.parametrize(
    "case",
    [
        (False, False, "budget", 15, 1, False, True),
        (True, False, "budget", 15, 1, True, False),
        (False, True, "budget", 15, 1, True, False),
        (True, True, "budget", 20, 1, True, False),
        (True, True, "budget", 20.1, 1, False, True),
        (True, True, "assertion", 15, 1, False, True),
        (True, True, "crash", 15, 3, False, True),
        (True, True, "timeout", 15, 1, False, True),
        (True, True, "wall", 15, 1, True, True),
        (False, False, "wall", 15, 1, False, True),
        (True, True, "pass", 5, 0, False, False),
        (None, True, "budget", 15, 1, False, True),
        (True, None, "budget", 15, 1, False, True),
    ],
)
def test_cpu_retry_judgment_depends_on_load_and_failure_kind(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, case: tuple[bool | None, bool | None, str, float, int, bool, bool]
) -> None:
    start, end, kind, cost, code, deferred, failed = case
    pytester.makeini("[pytest]\ntest_budget_s = 10\n")
    config = pytester.parseconfig("-p", "gate_runner_python.cli_budget")
    session = pytest.Session.from_config(config)
    session.exitstatus = pytest.ExitCode.OK
    finished = [False]

    def execute(args: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        assert "tmp_path_retention_policy=failed" in args
        finished[0] = True
        if kind == "wall":
            raise subprocess.TimeoutExpired(args, 900)
        results = next(word.split("=", 1)[1] for word in args if word.startswith("--gate-budget-results="))
        Path(results).write_text(
            json.dumps(
                {
                    "failures": {} if code == 0 else {_COSTLY: kind},
                    "budget": [_COSTLY] if kind == "budget" else [],
                    "ran": [_COSTLY] if code == 0 else [],
                    "cpu": {_COSTLY: [cost, 10]},
                }
            ),
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(args, code, "", "")

    reruns = BudgetReruns(config, machine=_machine(start=start, end=end, finished=finished), execute=execute)
    report = pytest.TestReport(_COSTLY, ("test_subject.py", 0, "test_costly"), {}, "passed", None, "call")
    reruns.over[_COSTLY] = report
    notes = pytester.path / "unjudged"
    monkeypatch.setenv("GATE_RUNNER_UNJUDGED", str(notes))
    reruns.pytest_sessionfinish(session)
    assert config.stash.get(RETRY_NOT_JUDGED, set()) == ({_COSTLY} if deferred else set())
    assert session.exitstatus == (pytest.ExitCode.TESTS_FAILED if failed else pytest.ExitCode.OK)
    assert config.stash.get(RETRY_PASSED, set()) == ({_COSTLY} if kind == "pass" else set())
    if deferred and kind == "budget":
        expected = f"{_COSTLY}: not judged: machine overloaded; {cost:.1f}s of CPU against 10s"
        assert expected in notes.read_text()
        reporter = TerminalLines()
        reruns.pytest_terminal_summary(reporter)
        assert expected in reporter.lines
    if kind == "budget" and cost > 20:
        assert "over twice the limit" in str(report.longrepr)


def test_a_teardown_error_is_never_classified_as_only_a_cpu_failure(pytester: pytest.Pytester) -> None:
    results = pytester.path / "results.json"
    config = pytester.parseconfig("-p", "gate_runner_python.cli_budget", "--gate-budget-rerun", f"--gate-budget-results={results}")
    reruns = BudgetReruns(config, machine=QuietMachine(lambda: True))
    nodeid = "test_subject.py::test_costly"
    report = pytest.TestReport(nodeid, ("test_subject.py", 0, "test_costly"), {}, "failed", "CPU limit", "call")
    report.user_properties.append(("cpu_budget_failure", "over"))
    reruns.pytest_runtest_logreport(report)
    error = pytest.TestReport(nodeid, ("test_subject.py", 0, "test_costly"), {}, "failed", "teardown error", "teardown")
    reruns.pytest_runtest_logreport(error)
    reruns.pytest_sessionfinish(pytest.Session.from_config(config))
    assert json.loads(results.read_text(encoding="utf-8")) == {
        "failures": {nodeid: "teardown error"},
        "budget": [],
        "unfinished": [],
        "other": [nodeid],
        "ran": [],
        "cpu": {},
    }


def _interrupted_executor(nodeid: str, kind: str, calls: list[list[str]]) -> Callable[..., subprocess.CompletedProcess[str]]:
    def execute(args: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        if kind == "timeout":
            raise subprocess.TimeoutExpired(args, 0)
        if kind == "killed":
            return subprocess.CompletedProcess(args, -signal.SIGKILL, "", "")
        path = Path(next(word.split("=", 1)[1] for word in args if word.startswith("--gate-budget-results=")))
        if kind == "assertion_timeout":
            Path(str(path) + ".active").write_text(json.dumps({"active": [nodeid], "failed": {nodeid: "assertion"}}), encoding="utf-8")
            raise subprocess.TimeoutExpired(args, 0)
        if kind == "thread":
            Path(str(path) + ".active").write_text(json.dumps({"active": [nodeid]}), encoding="utf-8")
            return subprocess.CompletedProcess(args, pytest.ExitCode.TESTS_FAILED, "", "")
        path.write_text(
            json.dumps(
                {
                    "failures": {} if kind == "pass" else {nodeid: kind},
                    "budget": [nodeid] if kind == "budget" else [],
                    "ran": [nodeid] if kind == "pass" else [],
                    "cpu": {nodeid: [15, 10]},
                }
            ),
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(args, int(kind != "pass"), "", "")

    return execute


@pytest.mark.parametrize("interruption", ["timeout", "worker"])
@pytest.mark.parametrize(
    ("loaded", "kind", "expected"),
    [
        (True, "pass", "pass"),
        (True, "assertion", "fail"),
        (True, "budget", "cpu"),
        (True, "timeout", "unfinished"),
        (True, "killed", "unfinished"),
        (True, "thread", "unfinished"),
        (True, "quiet", "pass"),
        (True, "assertion_timeout", "fail"),
        (False, "pass", "fail"),
    ],
)
def test_unfinished_tests_retry_only_under_load_and_never_cache_an_unfinished_pass(
    pytester: pytest.Pytester,
    interruption: str,
    *,
    loaded: bool,
    kind: str,
    expected: str,
) -> None:
    target = pytester.path / "outcomes.json"
    config = pytester.parseconfig("-p", "gate_runner_python.lanes_plugin")
    session = pytest.Session.from_config(config)
    session.exitstatus = pytest.ExitCode.TESTS_FAILED
    session.testsfailed = 1
    session.items = []
    nodeid = "test_subject.py::test_cut_off"
    calls: list[list[str]] = []
    probes = iter([True, False, False] if kind == "quiet" else [])
    reruns = BudgetReruns(
        config,
        machine=QuietMachine(
            lambda: next(probes, loaded),
            lambda _seconds: None,
            iter([0.0, float("inf")]).__next__,
            read=iter([CpuActivity(0, 0, 0, 4), CpuActivity(40 if loaded else 0, 10, 0, 4)]).__next__,
        ),
        execute=_interrupted_executor(nodeid, "pass" if kind == "quiet" else kind, calls),
    )
    config.pluginmanager.register(reruns)
    outcomes = Outcomes(config, str(target))
    outcomes.selected.add(nodeid)
    reruns.selected.add(nodeid)
    report = pytest.TestReport(nodeid, ("test_subject.py", 0, "test_cut_off"), {}, "failed", interruption, "call")
    if interruption == "worker":
        reruns.pytest_handlecrashitem(report)
    else:
        report.user_properties.append(("gate_unfinished", "timeout"))
    reruns.pytest_runtest_logreport(report)
    outcomes.pytest_runtest_logreport(report)
    reruns.pytest_sessionfinish(session)
    finish = outcomes.pytest_sessionfinish(session)
    next(finish)
    assert next(finish, None) is None
    assert len(calls) == int(loaded)
    assert session.exitstatus == (pytest.ExitCode.OK if expected in {"pass", "cpu"} else pytest.ExitCode.TESTS_FAILED)
    _assert_retry_outcomes(reruns, target, nodeid, expected)


def _unfinished_run(pytester: pytest.Pytester, calls: list[list[str]]) -> tuple[BudgetReruns, pytest.Session, str]:
    config = pytester.parseconfig("-p", "gate_runner_python.cli_budget")
    session = pytest.Session.from_config(config)
    session.exitstatus = pytest.ExitCode.TESTS_FAILED
    session.testsfailed = 1
    nodeid = "test_subject.py::test_cut_off"
    machine = QuietMachine(
        lambda: True,
        lambda _seconds: None,
        iter([0.0, float("inf")]).__next__,
        read=iter([CpuActivity(0, 0, 0, 4), CpuActivity(40, 10, 0, 4)]).__next__,
    )
    reruns = BudgetReruns(config, machine=machine, execute=_interrupted_executor(nodeid, "pass", calls))
    report = pytest.TestReport(nodeid, ("test_subject.py", 0, "test_cut_off"), {}, "failed", "timeout", "call")
    report.user_properties.append(("gate_unfinished", "timeout"))
    reruns.pytest_runtest_logreport(report)
    reruns.selected.add(nodeid)
    return reruns, session, nodeid


@pytest.mark.parametrize("missing", ["never started", "collection error", "nothing known"])
def test_a_rerun_pass_never_clears_a_run_that_left_other_tests_unrun(pytester: pytest.Pytester, missing: str) -> None:
    reruns, session, _nodeid = _unfinished_run(pytester, [])
    if missing == "never started":
        reruns.selected.add("test_subject.py::test_never_started")
    elif missing == "collection error":
        reruns.collect_failed.add("test_broken.py")
    else:
        reruns.selected.clear()
    reruns.pytest_sessionfinish(session)
    assert session.exitstatus == pytest.ExitCode.TESTS_FAILED


def test_a_rerun_pass_clears_a_run_where_every_other_test_finished(pytester: pytest.Pytester) -> None:
    reruns, session, nodeid = _unfinished_run(pytester, [])
    reruns.pytest_runtest_logreport(
        pytest.TestReport("test_subject.py::test_ok", ("test_subject.py", 1, "test_ok"), {}, "passed", None, "call")
    )
    reruns.selected.add("test_subject.py::test_ok")
    reruns.pytest_runtest_logfinish("test_subject.py::test_ok")
    reruns.pytest_sessionfinish(session)
    assert session.exitstatus == pytest.ExitCode.OK
    assert reruns.config.stash.get(RETRY_RECOVERED, set()) == {nodeid}


def test_a_rerun_that_executed_nothing_is_never_a_pass(pytester: pytest.Pytester) -> None:
    config = pytester.parseconfig("-p", "gate_runner_python.cli_budget")
    session = pytest.Session.from_config(config)
    session.exitstatus = pytest.ExitCode.OK
    nodeid = "test_subject.py::test_costly"

    def execute(args: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        results = next(word.split("=", 1)[1] for word in args if word.startswith("--gate-budget-results="))
        Path(results).write_text(json.dumps({"failures": {}, "budget": [], "ran": []}), encoding="utf-8")
        return subprocess.CompletedProcess(args, 0, "", "")

    machine = QuietMachine(
        lambda: False,
        lambda _seconds: None,
        iter([0.0, 31.0]).__next__,
        read=iter([CpuActivity(0, 0, 0, 4), CpuActivity(0, 10, 0, 4)]).__next__,
    )
    reruns = BudgetReruns(config, machine=machine, execute=execute)
    reruns.over[nodeid] = pytest.TestReport(nodeid, ("test_subject.py", 0, "test_costly"), {}, "passed", None, "call")
    reruns.pytest_sessionfinish(session)
    assert session.exitstatus == pytest.ExitCode.TESTS_FAILED
    assert config.stash.get(RETRY_PASSED, set()) == set()


def _assert_retry_outcomes(reruns: BudgetReruns, target: Path, nodeid: str, expected: str) -> None:
    recorded = json.loads(target.read_text(encoding="utf-8"))
    assert reruns.config.stash.get(RETRY_PASSED, set()) == ({nodeid} if expected == "pass" else set())
    assert reruns.config.stash.get(RETRY_UNFINISHED, set()) == ({nodeid} if expected == "unfinished" else set())
    assert recorded["not_judged"] == ([nodeid] if expected in {"cpu", "unfinished"} else [])
    assert recorded["failed"] == ([] if expected in {"pass", "cpu", "unfinished"} else [nodeid])
    reporter = TerminalLines()
    reruns.pytest_terminal_summary(reporter)
    if expected == "unfinished":
        assert reporter.lines == ["= not judged: machine overloaded", f"{nodeid}: not judged, machine overloaded, run again"]


def test_a_finished_assertion_failure_never_gets_an_overload_rerun(pytester: pytest.Pytester) -> None:
    config = pytester.parseconfig("-p", "gate_runner_python.cli_budget")
    session = pytest.Session.from_config(config)
    session.exitstatus = pytest.ExitCode.TESTS_FAILED
    calls: list[list[str]] = []
    nodeid = "test_subject.py::test_assertion"
    reruns = BudgetReruns(config, machine=QuietMachine(lambda: True), execute=_interrupted_executor(nodeid, "pass", calls))
    reruns.pytest_runtest_logreport(pytest.TestReport(nodeid, ("test_subject.py", 0, "test_assertion"), {}, "failed", "assertion", "call"))
    reruns.pytest_sessionfinish(session)
    assert not calls
    assert session.exitstatus == pytest.ExitCode.TESTS_FAILED


def test_signal_timeout_is_identified_from_the_raising_plugin_without_waiting(pytester: pytest.Pytester) -> None:
    pytester.makeconftest(
        "import json, subprocess\nfrom pathlib import Path\nimport pytest\n"
        "from gate_runner.machine_load import QuietMachine\n"
        "from gate_runner.cpu_activity import CpuActivity\n"
        "from gate_runner_python.cli_budget import BudgetReruns\n"
        "def execute(args, **kwargs):\n"
        "    target = next(word.split('=', 1)[1] for word in args if word.startswith('--gate-budget-results='))\n"
        "    Path(target).write_text(json.dumps({'failures': {}, 'budget': [], 'ran': [args[-1]]}), encoding='utf-8')\n"
        "    return subprocess.CompletedProcess(args, 0, '', '')\n"
        "@pytest.hookimpl(trylast=True)\n"
        "def pytest_configure(config):\n"
        "    config.pluginmanager.unregister(name='gate-budget-reruns')\n"
        "    machine = QuietMachine(lambda: True, lambda _: None, iter([0., float('inf')]).__next__, "
        "read=iter([CpuActivity(0, 0, 0, 4), CpuActivity(40, 10, 0, 4)]).__next__)\n"
        "    reruns = BudgetReruns(config, machine=machine, execute=execute, cpu_seconds=lambda: 0.)\n"
        "    config.pluginmanager.register(reruns, 'gate-budget-reruns')\n"
    )
    pytester.makepyfile(
        "import pytest_timeout\n"
        "def test_cut_off(request, monkeypatch):\n"
        "    monkeypatch.setattr(pytest_timeout, 'dump_stacks', lambda _: None)\n"
        "    settings = pytest_timeout.Settings(timeout=0, method='signal', func_only=True, disable_debugger_detection=True)\n"
        "    pytest_timeout.timeout_sigalrm(request.node, settings)\n"
    )
    result = pytester.runpytest_subprocess("-p", "gate_runner_python.lanes_plugin")
    assert result.ret == pytest.ExitCode.OK
    result.assert_outcomes(passed=1)


@pytest.mark.parametrize("workers", [0, 2])
@pytest.mark.parametrize("lane", ["parallel", "serial", "quarantine"])
def test_overloaded_tests_are_named_and_retry_whole_without_receipts(
    project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], workers: int, lane: str
) -> None:
    root = project(a="import pytest\n" + (f"@pytest.mark.{lane}\n" if lane != "parallel" else "") + "def test_costly():\n    pass\n")
    (root / "conftest.py").write_text(
        "import json, subprocess\nfrom pathlib import Path\nimport pytest\n"
        "from gate_runner.machine_load import QuietMachine\n"
        "from gate_runner.cpu_activity import CpuActivity\n"
        "from gate_runner_python.cli_budget import BudgetReruns\n"
        "def pytest_sessionstart(session):\n"
        "    config = session.config\n"
        "    config.pluginmanager.unregister(name='gate-budget-reruns')\n"
        "    machine = QuietMachine(lambda: True, lambda _: None, iter([0., 31.]).__next__, "
        "read=iter([CpuActivity(0, 0, 0, 4), CpuActivity(40, 10, 0, 4)]).__next__)\n"
        "    config.pluginmanager.register(BudgetReruns(config, machine=machine), 'gate-budget-reruns')\n"
        "@pytest.hookimpl(wrapper=True, tryfirst=True)\n"
        "def pytest_runtest_makereport(item, call):\n"
        "    report = yield\n"
        "    if call.when == 'call' and report.passed:\n"
        "        retry = item.config.getoption('--gate-budget-rerun')\n"
        "        if retry:\n"
        "            report.outcome = 'failed'\n"
        "            report.longrepr = 'synthetic CPU overrun'\n"
        "        report.user_properties.append(('cpu_budget_failure' if retry else 'cpu_budget_overrun', 'over'))\n"
        "        report.user_properties.append(('cpu_budget_cost', [15., 10.]))\n"
        "    return report\n"
    )
    retry = root / "retry.json"
    monkeypatch.setenv("BLUEPRINT_RELEASE_RETRY", str(retry))
    receipts = root / "receipts.json"
    args = [
        "test",
        "--cwd",
        str(root),
        "--receipts",
        str(receipts),
        "--",
        sys.executable,
        "-m",
        "gate_runner_python",
        "run",
        "--workers",
        str(workers),
        f"--pytest-args=-n {workers}",
    ]
    assert gate_main(args, stdin=io.StringIO("test_a.py\tkey\n")) == 0
    assert "test_a.py::test_costly: not judged: machine overloaded; 15.0s of CPU against 10s" in capsys.readouterr().out
    assert not Receipts(receipts).has("test_a.py", "key")
    assert json.loads(retry.read_text()) == {}
    assert gate_main(args, stdin=io.StringIO("test_a.py\tkey\n")) == 0
    assert "not judged: machine overloaded" in capsys.readouterr().out
    assert not Receipts(receipts).has("test_a.py", "key")


QUIET_MACHINE = (
    "import pytest\nfrom gate_runner.machine_load import QuietMachine\n"
    "from gate_runner.cpu_activity import CpuActivity\n"
    "from gate_runner_python.cli_budget import BudgetReruns, _cpu_seconds\n"
    "def quiet(config, cpu_seconds=_cpu_seconds):\n"
    "    config.pluginmanager.unregister(name='gate-budget-reruns')\n"
    "    readings = iter([CpuActivity(0, 0, 0, 4), CpuActivity(0, 10, 0, 4)] * 10)\n"
    "    reruns = BudgetReruns(config, machine=QuietMachine(lambda: False, read=readings.__next__), cpu_seconds=cpu_seconds)\n"
    "    config.pluginmanager.register(reruns, 'gate-budget-reruns')\n"
)


@pytest.fixture
def _budget_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.setenv("PYTEST_PLUGINS", "xdist.plugin,pytest_timeout")
    monkeypatch.delenv("GATE_RUNNER_UNJUDGED", raising=False)


def _run(root: Path, *, progress: Path, extra: tuple[str, ...]) -> Outcome:
    return run_tests(["."], cwd=root, env=os.environ, progress=progress, extra=extra)


@pytest.mark.parametrize("strict", [False, True])
@pytest.mark.parametrize("workers", [0, 2])
@pytest.mark.parametrize("rerun", ["over", "fast", "fails"])
def test_cpu_overruns_are_rerun_once_after_all_workers_exit(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, *, strict: bool, workers: int, rerun: str
) -> None:
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.setenv("GATE_TEST_BUDGET", "strict" if strict else "warn")
    pytester.makeini("[pytest]\ntest_budget_s = 1\n")
    pytester.makeconftest(
        QUIET_MACHINE + "import os\nfrom pathlib import Path\n"
        "@pytest.hookimpl(trylast=True)\n"
        "def pytest_configure(config):\n"
        "    retry = config.getoption('--gate-budget-rerun', default=False)\n"
        f"    cost = 0.5 if retry and {rerun == 'fast'!r} else 2.5\n"
        "    quiet(config, iter([0., cost]).__next__)\n"
        "def pytest_sessionstart(session):\n"
        "    if hasattr(session.config, 'workerinput'):\n"
        "        Path(f'worker-{os.getpid()}').touch()\n"
        "def pytest_sessionfinish(session):\n"
        "    Path(f'worker-{os.getpid()}').unlink(missing_ok=True)\n"
    )
    pytester.makepyfile(
        "from pathlib import Path\nimport pytest\n"
        "@pytest.mark.slow(budget=100)\n"
        "def test_costly(request):\n"
        "    retry = request.config.getoption('--gate-budget-rerun', default=False)\n"
        "    if retry:\n"
        "        assert not hasattr(request.config, 'workerinput')\n"
        "        assert not list(Path('.').glob('worker-*'))\n"
        f"        assert {rerun != 'fails'!r}, 'rerun assertion'\n"
        "    with Path('runs').open('a') as log:\n        log.write('r' if retry else 'i')\n"
    )
    result = pytester.runpytest_subprocess(
        "-p", "gate_runner_python.lanes_plugin", "-p", "xdist.plugin", "-n", str(workers), "-W", "error", "--tb=no"
    )
    assert result.ret == (0 if rerun == "fast" else 1)
    assert (pytester.path / "runs").read_text() == ("i" if rerun == "fails" else "ir")
    result.stdout.fnmatch_lines(["*Rerunning*CPU*alone*"])
    if rerun == "fails":
        result.stdout.fnmatch_lines(["*rerun assertion*"])


@pytest.mark.parametrize("workers", [0, 2])
@pytest.mark.parametrize("extra", [(), ("-x",)])
def test_a_cpu_rerun_failure_never_awards_a_suite_receipt(project: Callable[..., Path], workers: int, extra: tuple[str, ...]) -> None:
    root = project(a="def test_a():\n    pass\n", b="def test_b():\n    pass\n")
    (root / "pytest.ini").write_text("[pytest]\ntest_budget_s = 1\n")
    (root / "conftest.py").write_text(
        QUIET_MACHINE + "@pytest.hookimpl(trylast=True)\n"
        "def pytest_configure(config):\n    quiet(config, iter([0., 2., 2., 4.]).__next__)\n"
    )
    progress = root / "passed"
    outcome = _run(root, progress=progress, extra=("-n", str(workers), *extra))
    assert outcome.failed == ("test_a.py::test_a", "test_b.py::test_b")
    assert not outcome.ok
    assert outcome.passed == ()
    assert not progress.exists() or not progress.read_text()


@pytest.mark.parametrize("mode", ["args", "addopts", "append", "collection", "usage"])
def test_isolated_cpu_retry_preserves_coverage_and_reports_infrastructure_errors(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    monkeypatch.setenv("COVERAGE_FILE", str(pytester.path / ".coverage"))
    (pytester.path / ".coveragerc").write_text("[run]\npatch = subprocess\n")
    coverage = ["--cov=subject", "--cov-fail-under=100", "--cov-report=term"]
    if mode == "append":
        coverage += ["--cov-append"]
    pytester.makeini("[pytest]\ntest_budget_s = .1\n" + ("addopts = " + " ".join(coverage) if mode == "addopts" else ""))
    pytester.makepyfile(subject="def first():\n    return 1\ndef second():\n    return 2\n")
    pytester.makeconftest(
        QUIET_MACHINE + "@pytest.hookimpl(trylast=True)\n"
        "def pytest_configure(config):\n"
        "    quiet(config)\n"
        "    if config.getoption('--gate-budget-rerun', default=False):\n"
        + ("        raise pytest.UsageError('retry infrastructure sentinel')\n" if mode == "usage" else "        pass\n")
    )
    pytester.makepyfile(
        "from pathlib import Path\nimport time\nimport subject\nimport sys\nimport os\n"
        "def test_costly(request):\n"
        "    if request.config.getoption('--gate-budget-rerun', default=False):\n"
        "        assert sys.gettrace() is None\n"
        "        assert not any(k.startswith(('COVERAGE_', 'COV_CORE_')) for k in os.environ)\n"
        "    subject.first()\n"
        "    marker = Path('once')\n"
        "    if not marker.exists():\n"
        "        marker.touch()\n"
        + (
            "        Path('conftest.py').write_text(\"raise RuntimeError('retry infrastructure sentinel')\")\n"
            if mode == "collection"
            else ""
        )
        + "        end = time.process_time() + .2\n"
        "        while time.process_time() < end: pass\n"
        "def test_fast():\n    assert subject.second() == 2\n"
    )
    result = pytester.runpytest_subprocess(
        "-p",
        "gate_runner_python.lanes_plugin",
        "-p",
        "pytest_cov",
        "-n",
        "2",
        "--gate-runner-outcomes=" + str(pytester.path / "outcomes.json"),
        *(coverage if mode != "addopts" else []),
    )
    assert result.ret == (1 if mode in {"collection", "usage"} else 0)
    outcomes = json.loads((pytester.path / "outcomes.json").read_text())
    assert outcomes["closed"] is True
    assert outcomes["clean"] is (mode not in {"collection", "usage"})
    if mode in {"collection", "usage"}:
        assert "retry infrastructure sentinel" in result.stdout.str() + result.stderr.str()
    data = subprocess.run(
        [sys.executable, "-m", "coverage", "json", "-o", "coverage.json"],
        cwd=pytester.path,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert data.returncode == 0
    recorded = json.loads((pytester.path / "coverage.json").read_text())
    assert recorded["totals"]["percent_covered"] == 100


def test_a_successful_cpu_retry_records_the_completed_suite(project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch) -> None:
    root = project(
        a="from pathlib import Path\nimport time\ndef test_a():\n"
        "    marker = Path('once')\n    if not marker.exists():\n        marker.touch()\n"
        "        end = time.process_time() + .2\n        while time.process_time() < end: pass\n"
    )
    (root / "pytest.ini").write_text("[pytest]\ntest_budget_s = .1\n")
    (root / "conftest.py").write_text(QUIET_MACHINE + "@pytest.hookimpl(trylast=True)\ndef pytest_configure(config):\n    quiet(config)\n")
    progress = root / "passed"
    retry = root / "retry.json"
    monkeypatch.setenv("BLUEPRINT_RELEASE_RETRY", str(retry))
    outcome = _run(root, progress=progress, extra=("-n", "2"))
    assert outcome.ok
    assert outcome.failed == ()
    assert progress.read_text().strip()
    assert json.loads(retry.read_text()) == {}


@pytest.mark.parametrize("strict", [False, True])
@pytest.mark.parametrize("broken", [False, True])
def test_hypothesis_deadlines_are_disabled_only_everyday_and_assertions_still_fail(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, *, strict: bool, broken: bool
) -> None:
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.setenv("GATE_TEST_BUDGET", "strict" if strict else "warn")
    pytester.makepyfile(
        "import time\nfrom hypothesis import given, settings, strategies as st\n"
        "@settings(deadline=1, max_examples=1, derandomize=True)\n@given(st.just(0))\n"
        "def test_example(value):\n"
        "    end = time.process_time() + .01\n"
        "    while time.process_time() < end:\n        pass\n"
        f"    assert {not broken!r}, 'real assertion'\n"
    )
    result = pytester.runpytest_subprocess("-p", "gate_runner_python.lanes_plugin", "-p", "_hypothesis_pytestplugin")
    result.assert_outcomes(**({"failed": 1} if strict or broken else {"passed": 1}))
    if broken:
        result.stdout.fnmatch_lines(["*real assertion*"])
    elif strict:
        result.stdout.fnmatch_lines(["*DeadlineExceeded*"])
