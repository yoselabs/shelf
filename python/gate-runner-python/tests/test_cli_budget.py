from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest
from gate_runner_python.stages import run_tests

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from gate_runner_python.stages import Outcome

pytestmark = pytest.mark.usefixtures("_budget_environment")


@pytest.fixture
def _budget_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.setenv("PYTEST_PLUGINS", "xdist.plugin,pytest_timeout")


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
        "import os\nfrom pathlib import Path\nfrom gate_runner_python import cli_budget\n"
        "def pytest_configure(config):\n"
        "    retry = config.getoption('--gate-budget-rerun', default=False)\n"
        f"    cost = 0.5 if retry and {rerun == 'fast'!r} else 2.5\n"
        "    cli_budget._cpu_seconds = iter([0., cost]).__next__\n"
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
        "from gate_runner_python import cli_budget\n"
        "def pytest_configure():\n    cli_budget._cpu_seconds = iter([0., 2., 2., 4.]).__next__\n"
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
        "import pytest\n"
        "def pytest_configure(config):\n"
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
