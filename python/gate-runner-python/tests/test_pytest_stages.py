from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest
from gate_runner import Receipts, gate_lease
from gate_runner.cli import main as gate_main
from gate_runner.runner import RUNNER_IDLE_S
from gate_runner_python import stages as run_module
from gate_runner_python.cli import main
from gate_runner_python.stages import run_tests

if TYPE_CHECKING:
    from collections.abc import Callable

_LOWEST_PRIORITY = 19


@pytest.mark.parametrize("entry", ["cli", "library"])
@pytest.mark.slow(budget=60, reason="runs a real pytest session to inspect its inherited git environment")
def test_pytest_starts_without_git_location(project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, entry: str) -> None:
    location = (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_PREFIX",
        "GIT_COMMON_DIR",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_NAMESPACE",
        "GIT_IMPLICIT_WORK_TREE",
    )
    root = project(a=f"import os\ndef test_environment():\n    assert not set({location!r}).intersection(os.environ)\n")
    for name in location:
        monkeypatch.setenv(name, str(root / "unused"))
    if entry == "cli":
        monkeypatch.chdir(root)
        assert main(["run", "--workers", "1", "test_a.py"]) == 0
    else:
        assert run_tests(["test_a.py"], cwd=root, env=os.environ).ok


@pytest.mark.parametrize("strict", [False, True])
@pytest.mark.parametrize("workers", [0, 2])
def test_cpu_overruns_warn_everyday_and_fail_in_release(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, *, strict: bool, workers: int
) -> None:
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.setenv("GATE_TEST_BUDGET", "strict" if strict else "warn")
    pytester.makeini("[pytest]\ntest_budget_s = 1\n")
    pytester.makeconftest(
        "from gate_runner_python import cli_budget\ndef pytest_configure():\n    cli_budget._cpu_seconds = iter([0., 2.5]).__next__\n"
    )
    pytester.makepyfile("def test_costly():\n    pass\n")
    result = pytester.runpytest_subprocess("-p", "gate_runner_python.lanes_plugin", "-p", "xdist.plugin", "-n", str(workers), "-W", "error")
    result.assert_outcomes(**({"failed": 1} if strict else {"passed": 1}))
    result.stdout.fnmatch_lines(["*test_costly*2.5s*1s*"])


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


@pytest.mark.slow(budget=60, reason="runs real pytest to observe whether xdist workers were started")
def test_explicit_serial_pytest_argument_overrides_the_repo_pool(project: Callable[..., Path]) -> None:
    root = project(a="\n".join(f'def test_{i}(request):\n    assert not hasattr(request.config, "workerinput")\n' for i in range(40)))
    outcome = _run(root, workers=4, extra=("-n", "0"))
    assert outcome.ok
    assert outcome.tests == 40


@pytest.mark.parametrize(("functions", "parallel"), [(5, False), (40, True)])
@pytest.mark.slow(budget=60, reason="runs real pytest to observe the worker pool and preserve the selected test count")
def test_small_selections_avoid_the_pool_without_changing_the_paths(
    project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, functions: int, *, parallel: bool
) -> None:
    monkeypatch.setattr(os, "getloadavg", lambda: (0.0, 0.0, 0.0))
    monkeypatch.setattr(os, "sched_getaffinity", Mock(return_value=set(range(14))), raising=False)
    root = project(
        a="\n".join(f'def test_{i}(request):\n    assert hasattr(request.config, "workerinput") is {parallel}\n' for i in range(functions)),
        outside="def test_outside():\n    assert False\n",
    )
    outcome = _run(root, "test_a.py", workers=4)
    assert outcome.ok
    assert outcome.tests == functions


@pytest.mark.parametrize("extra", [(), ("-n", "2"), ("--numprocesses=2",)])
@pytest.mark.slow(budget=60, reason="runs real pytest to observe a loaded worker cap and an explicit xdist override")
def test_a_loaded_box_reduces_the_repo_pool_unless_pytest_workers_are_explicit(
    project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, extra: tuple[str, ...]
) -> None:
    monkeypatch.setattr(os, "getloadavg", lambda: (33.0, 30.0, 20.0))
    monkeypatch.setattr(os, "sched_getaffinity", Mock(return_value=set(range(14))), raising=False)
    root = project(a="\n".join(f'def test_{i}(request):\n    assert hasattr(request.config, "workerinput")\n' for i in range(40)))
    said: list[str] = []
    outcome = _run(root, workers=4, extra=extra, on_output=said.append)
    assert outcome.ok
    assert outcome.tests == 40
    assert extra or "pool: 3 workers" in "".join(said)


def _run(root: Path, *paths: str, **kw: object):
    return run_tests(list(paths) or ["."], cwd=root, **{"env": os.environ, **kw})  # type: ignore[arg-type]


@pytest.mark.slow(budget=90, reason="starts real pytest with the installed sandbox plugins: 32 s under a loaded gate")
def test_passing_tests_make_an_ok_outcome(project: Callable[..., Path]) -> None:
    root = project(a="def test_a():\n    assert True\n")
    outcome = _run(root)
    assert outcome.ok
    assert [s.name for s in outcome.stages] == ["parallel"]


@pytest.mark.slow(budget=60, reason="starts real pytest with the installed sandbox plugins: 22 s under a loaded gate")
def test_a_failing_test_makes_the_outcome_not_ok(project: Callable[..., Path]) -> None:
    root = project(a="def test_a():\n    assert False\n")
    outcome = _run(root)
    assert not outcome.ok
    assert outcome.stages[0].returncode == 1


@pytest.mark.slow(budget=45, reason="starts two pytest stages, each importing the whole sandbox plugin set: 22 s under a loaded full gate")
def test_serial_tests_run_after_the_parallel_ones_in_a_stage_of_their_own(project: Callable[..., Path]) -> None:
    root = project(
        a="import pytest\n\n@pytest.mark.serial\ndef test_s():\n    assert True\n\ndef test_p():\n    assert True\n",
    )
    outcome = _run(root)
    assert [s.name for s in outcome.stages] == ["parallel", "serial"]
    assert outcome.ok


@pytest.mark.slow(budget=90, reason="starts real parallel and quarantine pytest stages with sandbox plugins: 28 s under load")
def test_a_failing_quarantined_test_is_reported_and_never_blocks(project: Callable[..., Path]) -> None:
    root = project(
        a="import pytest\n\n@pytest.mark.quarantine\ndef test_flaky():\n    assert False\n\ndef test_fine():\n    assert True\n",
    )
    outcome = _run(root)
    assert outcome.ok
    assert outcome.quarantined_failed
    assert [s.name for s in outcome.stages] == ["parallel", "quarantine"]


@pytest.mark.slow(budget=60, reason="starts real pytest with the installed sandbox plugins: 18 s at load 38 for a 0.2 s test (2026-12-16)")
def test_a_stage_with_no_tests_is_not_a_failure(project: Callable[..., Path]) -> None:
    root = project(a="def test_a():\n    assert True\n")
    assert _run(root).ok


@pytest.mark.parametrize(
    ("extra", "selected"),
    [(("--gate-runner-skip-long",), (False,)), (("-m", "long"), (True,)), ((), (False, True))],
)
def test_long_selection_holds_in_every_lane(project: Callable[..., Path], extra: tuple[str, ...], selected: tuple[bool, ...]) -> None:
    root = project(
        a="import pytest\n"
        + "\n".join(
            f"@pytest.mark.{lane}\n" * (lane != "parallel")
            + ("@pytest.mark.long\n" if long else "")
            + f"def test_{lane}_{long}():\n    pass\n"
            for lane in ("parallel", "serial", "quarantine")
            for long in (False, True)
        )
    )
    (root / "pytest.ini").write_text(
        "[pytest]\naddopts = --strict-markers\nmarkers =\n    long: opt in\n    serial: alone\n    quarantine: flaky\n"
    )
    outcome = _run(root, extra=extra, env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"})
    assert outcome.ok
    assert outcome.tests == (3 if extra else 6)
    assert outcome.passed == (".",)
    assert set(outcome.durations) == {
        f"test_a.py::test_{lane}_{long}" for lane in ("parallel", "serial", "quarantine") for long in selected
    }


def test_a_clean_fully_deselected_suite_can_receive_a_selection_receipt(project: Callable[..., Path]) -> None:
    root = project(a="import pytest\n@pytest.mark.long\ndef test_expensive():\n    assert False\n")
    (root / "pytest.ini").write_text("[pytest]\naddopts = --strict-markers\nmarkers =\n    long: opt in\n")
    outcome = _run(root, extra=("--gate-runner-skip-long",), env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"})
    assert outcome.ok
    assert outcome.tests == 0
    assert outcome.passed == (".",)


def test_skipping_long_preserves_unregistered_projects_and_their_default_marks(project: Callable[..., Path]) -> None:
    root = project(a="import pytest\n@pytest.mark.browser\ndef test_browser():\n    assert False\ndef test_ok():\n    pass\n")
    (root / "pytest.ini").write_text('[pytest]\naddopts = --strict-markers -m "not browser"\nmarkers =\n    browser: optional\n')
    outcome = _run(root, extra=("--gate-runner-skip-long",), env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"})
    assert outcome.ok
    assert outcome.tests == 1


@pytest.mark.slow(budget=90, reason="starts two pytest-xdist workers, each importing the whole sandbox plugin set: 34 s under load")
def test_workers_run_the_parallel_stage_across_processes(project: Callable[..., Path]) -> None:
    root = project(a="def test_a():\n    assert True\n", b="def test_b():\n    assert True\n")
    assert _run(root, workers=2).ok


@pytest.mark.slow(budget=60, reason="starts real pytest with the installed sandbox plugins: 18 s at load 38 for a 0.2 s test (2026-12-16)")
def test_a_test_that_outlives_the_wall_limit_is_stopped_and_named(project: Callable[..., Path]) -> None:
    root = project(a="import time\n\ndef test_slow():\n    time.sleep(30)\n")
    outcome = _run(root, wall=1.0)
    assert not outcome.ok
    assert outcome.stages[0].stopped == "wall"


@pytest.mark.slow(budget=60, reason="starts real pytest with the installed sandbox plugins: 18 s at load 38 for a 0.2 s test (2026-12-16)")
def test_a_run_that_goes_silent_is_stopped_by_the_idle_limit(project: Callable[..., Path]) -> None:
    root = project(a="import time\n\ndef test_hang():\n    time.sleep(30)\n")
    outcome = _run(root, idle=1.0)
    assert not outcome.ok
    assert outcome.stages[0].stopped == "idle"


def test_stall_never_awards_a_pass_even_with_a_zero_exit_code() -> None:
    outcome = run_module.Outcome((run_module.Stage("parallel", 0, 0.2, "stall"),))
    assert not outcome.ok
    assert outcome.passed == ()


def test_failed_ids_survive_the_stage_report(project: Callable[..., Path]) -> None:
    root = project(a="def test_a():\n    pass\n", b="def test_b():\n    assert False\n")
    outcome = _run(root, "test_a.py", "test_b.py", env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"})
    assert not outcome.ok
    assert outcome.passed == ("test_a.py",)
    assert outcome.failed == ("test_b.py::test_b",)


def test_release_retry_runs_only_failed_nodes_of_completed_suites(project: Callable[..., Path]) -> None:
    root = project(a="def test_ok():\n    pass\ndef test_bad():\n    assert False\n")
    env = {**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "BLUEPRINT_RELEASE_RETRY": str(root / "retry.json")}
    first = _run(root, "test_a.py", env=env)
    second = _run(root, "test_a.py", env=env)
    assert not first.ok
    assert not second.ok
    assert first.tests == 2
    assert second.tests == 1
    assert second.failed == ("test_a.py::test_bad",)


def test_release_recovery_receipts_the_original_suite_without_repeating_its_passes(
    project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    root = project(
        a="from pathlib import Path\n"
        "def test_ok():\n    with Path('passes').open('a') as log:\n        log.write('x')\n"
        "def test_flake():\n    seen = Path('seen')\n    if not seen.exists():\n        seen.touch()\n        assert False\n"
    )
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.setenv("BLUEPRINT_RELEASE_RETRY", str(root / "retry.json"))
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
        "1",
    ]
    plan = "test_a.py\tkey\n"
    assert gate_main(args, stdin=io.StringIO(plan)) == 1
    assert not Receipts(receipts).has("test_a.py", "key")
    assert gate_main(args, stdin=io.StringIO(plan)) == 0
    assert Receipts(receipts).has("test_a.py", "key")
    assert (root / "passes").read_text() == "x"


@pytest.mark.parametrize("broken", ["collection", "plugin", "unconfigure", "maxfail", "wall"])
def test_incomplete_release_suites_retry_whole(project: Callable[..., Path], broken: str) -> None:
    root = project(a="def test_ok():\n    pass\ndef test_bad():\n    assert False\n")
    env = {**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "BLUEPRINT_RELEASE_RETRY": str(root / "retry.json")}
    if broken == "collection":
        (root / "test_b.py").write_text("raise RuntimeError('collection')\n")
    elif broken == "plugin":
        (root / "conftest.py").write_text("def pytest_sessionfinish():\n    raise RuntimeError('plugin')\n")
    elif broken == "unconfigure":
        (root / "conftest.py").write_text("def pytest_unconfigure():\n    raise RuntimeError('plugin')\n")
    first = _run(root, ".", env=env, extra=("--maxfail=1",) if broken == "maxfail" else (), wall=0.01 if broken == "wall" else 60)
    assert not first.ok
    (root / "test_b.py").unlink(missing_ok=True)
    (root / "conftest.py").unlink(missing_ok=True)
    second = _run(root, ".", env=env)
    assert second.tests == 2
    assert not second.ok


def test_a_plugin_crash_discards_early_suite_pass_reports(project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch) -> None:
    root = project(a="def test_ok():\n    pass\n")
    (root / "conftest.py").write_text("def pytest_sessionfinish():\n    raise RuntimeError('plugin')\n")
    passed = root / "passed"
    monkeypatch.chdir(root)
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.setenv("GATE_RUNNER_PASSED", str(passed))
    monkeypatch.setenv("BLUEPRINT_RELEASE_RETRY", str(root / "retry.json"))
    assert main(["run", "."]) == 1
    assert passed.read_text() == ""


@pytest.mark.slow(budget=60, reason="stops a real serial pytest stage after a completed parallel failure")
def test_a_stopped_serial_suite_does_not_discard_a_completed_parallel_failure(project: Callable[..., Path]) -> None:
    root = project(
        a="def test_ok():\n    pass\ndef test_bad():\n    assert False\n",
        b="import pytest, time\n@pytest.mark.serial\ndef test_serial():\n    time.sleep(30)\n",
    )
    retry = root / "retry.json"
    env = {**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "BLUEPRINT_RELEASE_RETRY": str(retry)}
    first = _run(root, "test_a.py", "test_b.py", env=env, wall=5)
    assert not first.ok
    assert first.stages[-1].stopped == "wall"
    assert json.loads(retry.read_text()) == {"test_a.py": ["test_a.py::test_bad"]}


@pytest.mark.parametrize("manifest", [True, False])
def test_a_worker_stopped_at_maxfail_cannot_award_an_unstarted_serial_suite(project: Callable[..., Path], *, manifest: bool) -> None:
    root = project(a=PASSES, b=FAILS, c="import pytest\n\n@pytest.mark.serial\ndef test_serial():\n    pass\n")
    if not manifest:
        (root / "conftest.py").write_text(
            "import pathlib, pytest\n"
            "@pytest.hookimpl(trylast=True)\n"
            "def pytest_sessionfinish(session):\n"
            "    pathlib.Path(session.config.getoption('--gate-runner-lanes')).unlink()\n"
        )
    outcome = _run(
        root,
        "test_a.py",
        "test_b.py",
        "test_c.py",
        extra=("--maxfail=1",),
        env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
    )
    assert not outcome.ok
    assert outcome.passed == (("test_a.py",) if manifest else ())
    assert outcome.failed == ("test_b.py::test_no",)
    assert [stage.name for stage in outcome.stages] == ["parallel"]


def test_the_cli_names_the_stall_and_its_duration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "pytest.py").write_text("import time\ntime.sleep(30)\n")
    monkeypatch.chdir(tmp_path)
    assert main(["run", "--stall", "0.2", "."]) == 1
    assert "no output and no CPU for 0.2 s; process tree stopped" in capsys.readouterr().err


@pytest.mark.slow(budget=60, reason="starts real pytest with the installed sandbox plugins: 18 s at load 38 for a 0.2 s test (2026-12-16)")
def test_the_output_of_every_stage_reaches_the_caller(project: Callable[..., Path]) -> None:
    root = project(a="def test_a():\n    print('hello from a test')\n")
    lines: list[str] = []
    _run(root, on_output=lines.append, extra=("-s",))
    assert any("hello from a test" in line for line in lines)


@pytest.mark.parametrize("paths", [["test_a.py"], ["."]])
@pytest.mark.slow(budget=60, reason="starts real pytest with the installed sandbox plugins: 18 s at load 38 for a 0.2 s test (2026-12-16)")
def test_the_paths_are_the_selection(project: Callable[..., Path], paths: list[str]) -> None:
    root = project(a="def test_a():\n    assert True\n", b="def test_b():\n    assert False\n")
    assert _run(root, *paths).ok == (paths == ["test_a.py"])


@pytest.mark.slow(budget=60, reason="starts real pytest with the installed sandbox plugins: 18 s at load 38 for a 0.2 s test (2026-12-16)")
def test_the_outcome_counts_the_tests_it_collected(project: Callable[..., Path]) -> None:
    root = project(a="def test_a():\n    assert True\n\ndef test_b():\n    assert True\n")
    assert _run(root).tests == 2


def test_every_stage_gets_a_temp_root_of_its_own_that_is_gone_after(project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch) -> None:
    root = project(a="def test_a():\n    assert True\n")
    roots: list[str] = []

    def fake(_cmd: list[str], *, env: dict[str, str], **_kw: object) -> SimpleNamespace:
        roots.extend(env[k] for k in ("PYTEST_DEBUG_TEMPROOT",) if k in env)
        return SimpleNamespace(returncode=0, secs=0.0, timed_out=False)

    monkeypatch.setattr(run_module, "run_process", fake)
    env = {"PATH": os.environ["PATH"], "GATE_LEASE_ROOT": str(root / "leases")}
    _run(root, workers=1, env=env)
    assert roots
    assert not any(Path(r).exists() for r in roots)
    roots.clear()
    _run(root, workers=1, env={**env, "PYTEST_DEBUG_TEMPROOT": "/the/callers"})
    assert set(roots) == {"/the/callers"}


@pytest.mark.slow(budget=60, reason="starts real pytest with the installed sandbox plugins: 18 s at load 38 for a 0.2 s test (2026-12-16)")
def test_workers_left_to_the_box_run_a_small_selection_in_one_process(
    project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    root = project(a="def test_a():\n    assert True\n")
    commands: list[list[str]] = []
    real = run_module.run_process

    spy = Mock(wraps=real)
    monkeypatch.setattr(run_module, "run_process", spy)
    assert _run(root, workers=None).ok
    commands.extend(list(call.args[0]) for call in spy.call_args_list)
    assert commands
    assert all("-n" not in cmd for cmd in commands)


@pytest.mark.slow(budget=60, reason="starts real pytest with the installed sandbox plugins: 18 s at load 38 for a 0.2 s test (2026-12-16)")
def test_the_repos_own_marker_default_still_holds_in_every_stage(project: Callable[..., Path]) -> None:
    root = project(
        a="import pytest\n\n@pytest.mark.browser\ndef test_needs_a_browser():\n    assert False\n\ndef test_fine():\n    assert True\n",
    )
    (root / "pytest.ini").write_text('[pytest]\nmarkers =\n    serial: s\n    quarantine: q\n    browser: b\naddopts = -m "not browser"\n')
    outcome = _run(root)
    assert outcome.ok
    assert outcome.tests == 1


@pytest.mark.slow(budget=90, reason="starts real pytest at the lowest process priority: 37 s under a loaded gate")
def test_a_niced_run_starts_pytest_at_that_priority(project: Callable[..., Path]) -> None:
    base = os.nice(0)
    if base >= _LOWEST_PRIORITY:
        pytest.skip("the caller already runs at the lowest priority: a nice increment proves nothing")
    root = project(a=f"import os\n\ndef test_a():\n    assert os.nice(0) == {base + 1}\n")
    assert _run(root, nice=1).ok
    assert not _run(root).ok


@pytest.mark.slow(budget=60, reason="starts real pytest with the installed sandbox plugins: 18 s at load 38 for a 0.2 s test (2026-12-16)")
def test_a_hosts_ban_on_bytecode_does_not_reach_pytest_and_every_other_variable_does(project: Callable[..., Path]) -> None:
    root = project(
        a="import os, sys\n\ndef test_a():\n    assert 'PYTHONDONTWRITEBYTECODE' not in os.environ\n"
        "    assert not sys.dont_write_bytecode\n    assert os.environ['GATE_PASSTHROUGH'] == 'kept'\n",
    )
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "GATE_PASSTHROUGH": "kept"}
    assert _run(root, env=env).ok


@pytest.mark.slow(budget=60, reason="starts real pytest with the installed sandbox plugins: 18 s at load 38 for a 0.2 s test (2026-12-16)")
def test_the_outcome_holds_the_seconds_of_every_test(project: Callable[..., Path]) -> None:
    root = project(a="import time\n\ndef test_slow():\n    time.sleep(0.3)\n\ndef test_fast():\n    pass\n")
    seconds = _run(root).durations
    assert set(seconds) == {"test_a.py::test_slow", "test_a.py::test_fast"}
    assert seconds["test_a.py::test_slow"] >= 0.3


@pytest.mark.slow(budget=60, reason="starts real pytest with the installed sandbox plugins: 18 s at load 38 for a 0.2 s test (2026-12-16)")
def test_the_run_verb_writes_its_slowest_tests_and_seconds_per_package_where_the_gate_asks(
    project: Callable[..., Path], tmp_path: Path
) -> None:
    root = project(a="import time\n\ndef test_slow():\n    time.sleep(0.2)\n\ndef test_fast():\n    pass\n")
    detail = tmp_path / "detail"
    detail.mkdir()
    env = {**os.environ, "GATE_DETAIL_DIR": str(detail)}
    done = subprocess.run(
        [sys.executable, "-m", "gate_runner_python", "run", "--workers", "1", "."],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    body = json.loads((detail / "test.detail.json").read_text())
    assert body["slowest"][0]["test"] == "test_a.py::test_slow"
    assert body["slowest"][0]["seconds"] >= 0.2
    assert body["top5"][0].endswith("test_a.py::test_slow")
    assert body["packages"]["."] >= 0.2


PASSES = "def test_ok():\n    assert True\n"
FAILS = "def test_no():\n    assert False\n"
TEARDOWN = "import pytest\n\n@pytest.fixture\ndef broken():\n    yield\n    raise RuntimeError\n\ndef test_t(broken):\n    pass\n"
CRASH = "import os\n\ndef test_dies():\n    os._exit(3)\n"


def _passed(root: Path, monkeypatch: pytest.MonkeyPatch, suites: dict[str, str], *args: str) -> list[str]:
    (root / "pytest.ini").write_text("[pytest]\nmarkers =\n    serial: runs alone\n    quarantine: flaky\n")
    for name, body in suites.items():
        (root / name).mkdir()
        (root / name / f"test_{name.replace('-', '_')}.py").write_text(body)
    report = root / "passed"
    monkeypatch.chdir(root)
    monkeypatch.setenv("GATE_RUNNER_PASSED", str(report))
    for name in [n for n in os.environ if n == "GATE_RUNNER_FULL"]:
        monkeypatch.delenv(name)
    assert main(["run", "--nice", "0", *(args or ("--workers", "1")), *sorted(suites)]) == 1
    return report.read_text(encoding="utf-8").split() if report.is_file() else []


@pytest.mark.slow(budget=90, reason="starts real pytest with the installed sandbox plugins")
def test_suites_without_a_failure_are_named(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    suites = {"any": PASSES, "any-more": FAILS, "other": PASSES}
    assert _passed(tmp_path, monkeypatch, suites) == ["any", "other"]


@pytest.mark.slow(budget=90, reason="starts real pytest with the installed sandbox plugins")
def test_a_suite_left_unrun_by_an_early_stop_is_not_named(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert _passed(tmp_path, monkeypatch, {"a": FAILS, "b": PASSES}, "--workers", "1", "--pytest-args=-x -p no:randomly") == []


@pytest.mark.slow(budget=90, reason="starts real pytest with the installed sandbox plugins")
def test_a_teardown_error_invalidates_only_its_own_suite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert _passed(tmp_path, monkeypatch, {"a": PASSES, "b": TEARDOWN}) == ["a"]


@pytest.mark.parametrize("workers", [1, 2])
def test_first_failure_never_awards_unfinished_or_unstarted_lane_suites(project: Callable[..., Path], workers: int) -> None:
    root = project(
        a="def test_ok():\n    pass\n",
        b="def test_fail():\n    assert False\n\ndef test_later():\n    pass\n",
        c="import pytest\n\n@pytest.mark.serial\ndef test_serial():\n    pass\n",
    )
    outcome = _run(
        root,
        "test_a.py",
        "test_b.py",
        "test_c.py",
        workers=workers,
        extra=("--maxfail=1", "-p", "xdist.plugin", "-n", str(workers) if workers > 1 else "0"),
        env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
    )
    assert not outcome.ok
    assert set(outcome.passed) <= {"test_a.py"}
    if workers == 1:
        assert outcome.passed == ("test_a.py",)
    assert [stage.name for stage in outcome.stages] == ["parallel"]


def test_a_serial_first_failure_keeps_completed_suites_and_excludes_unstarted_quarantine(project: Callable[..., Path]) -> None:
    root = project(
        a="import pytest\n\n@pytest.mark.serial\ndef test_ok():\n    pass\n",
        b="import pytest\n\n@pytest.mark.serial\ndef test_bad():\n    assert False\n",
        c="import pytest\n\n@pytest.mark.quarantine\ndef test_later():\n    pass\n",
    )
    outcome = _run(
        root,
        "test_a.py",
        "test_b.py",
        "test_c.py",
        extra=("--maxfail=1",),
        env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
    )
    assert not outcome.ok
    assert outcome.passed == ("test_a.py",)
    assert [stage.name for stage in outcome.stages] == ["parallel", "serial"]


@pytest.mark.parametrize("workers", [1, 2])
def test_an_early_stop_does_not_award_a_long_deselected_suite(project: Callable[..., Path], workers: int) -> None:
    root = project(
        a="def test_ok():\n    pass\n",
        b="def test_bad():\n    assert False\n",
        c="import pytest\n@pytest.mark.long\ndef test_later():\n    pass\n",
    )
    (root / "pytest.ini").write_text("[pytest]\nmarkers =\n    long: opt in\n")
    output: list[str] = []
    outcome = _run(
        root,
        "test_a.py",
        "test_b.py",
        "test_c.py",
        extra=("--maxfail=1", "--gate-runner-skip-long", "-p", "xdist.plugin", "-n", str(workers) if workers > 1 else "0"),
        env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
        on_output=output.append,
    )
    assert set(outcome.passed) <= {"test_a.py"}
    if workers == 1:
        assert outcome.passed == ("test_a.py",)
    assert "stopped early" in "".join(output)


def test_a_killed_pytest_keeps_completed_suites_only(project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch) -> None:
    root = project(
        a="def test_ok():\n    pass\n",
        b="import os\ndef test_killed():\n    os._exit(3)\n",
        c="import pytest\n@pytest.mark.long\ndef test_later():\n    pass\n",
        d="import pytest\n@pytest.mark.serial\ndef test_serial():\n    pass\n",
    )
    (root / "pytest.ini").write_text("[pytest]\nmarkers =\n    long: opt in\n    serial: alone\n")
    monkeypatch.chdir(root)
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    report = root / "passed"
    monkeypatch.setenv("GATE_RUNNER_PASSED", str(report))
    assert main(["run", "--workers", "1", "--nice", "0", "--pytest-args=--gate-runner-skip-long", "."]) == 1
    assert report.read_text().splitlines() == []
    assert (
        main(
            [
                "run",
                "--workers",
                "1",
                "--nice",
                "0",
                "--pytest-args=--gate-runner-skip-long",
                "test_a.py",
                "test_b.py",
                "test_c.py",
                "test_d.py",
            ]
        )
        == 1
    )
    assert report.read_text().splitlines() == ["test_a.py"]


@pytest.mark.parametrize("changed", [False, True])
def test_a_red_run_reuses_completed_suites_and_names_a_recovered_flake(
    project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], *, changed: bool
) -> None:
    root = project(
        a="from pathlib import Path\n\ndef test_ok():\n    with Path('ran_a').open('a') as log:\n        log.write('x')\n",
        b="from pathlib import Path\n\ndef test_flake():\n    seen = Path('seen')\n    if not seen.exists():\n"
        "        seen.touch()\n        assert False\n",
        c="import pytest\n\n@pytest.mark.serial\ndef test_later():\n    pass\n",
    )
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.setenv("GATE_RUN_HISTORY", str(root / "machine.jsonl"))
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
        "1",
        "--nice",
        "0",
        "--pytest-args=--maxfail=1",
    ]
    plan = "test_a.py\ta\ntest_b.py\tb\ntest_c.py\tc\n"
    assert gate_main(args, stdin=io.StringIO(plan)) == 1
    assert Receipts(receipts).has("test_a.py", "a")
    assert not Receipts(receipts).has("test_b.py", "b")
    assert not Receipts(receipts).has("test_c.py", "c")
    assert "stopped early" in capsys.readouterr().out
    if changed:
        source = root / "test_a.py"
        source.write_text(source.read_text() + "\n")
        plan = plan.replace("test_a.py\ta\n", "test_a.py\ta2\n")
    assert gate_main(args, stdin=io.StringIO(plan)) == 0
    assert (root / "ran_a").read_text() == ("xx" if changed else "x")
    output = capsys.readouterr().err
    assert "flake: test_b.py" in output
    assert "test_b.py::test_flake" in output


@pytest.mark.slow(budget=90, reason="starts real pytest with the installed sandbox plugins")
def test_a_file_that_cannot_be_imported_keeps_its_suite_unnamed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert "b" not in _passed(tmp_path, monkeypatch, {"a": PASSES, "b": "import no_such_module\n"})


@pytest.mark.slow(
    budget=210, reason="two real xdist workers and a replacement import the sandbox plugins; loaded Linux measured 167.5 CPU s"
)
def test_a_worker_that_dies_does_not_name_its_suite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert "b" not in _passed(tmp_path, monkeypatch, {"a": PASSES, "b": CRASH}, "--workers", "2")


SESSIONS = """\
import pathlib

def pytest_sessionstart(session):
    if not hasattr(session.config, "workerinput"):
        with (pathlib.Path(__file__).parent / "sessions").open("a") as log:
            log.write("x")
"""
UNREPORTED = """
def pytest_unconfigure(config):
    if path := config.getoption("--gate-runner-lanes"):
        pathlib.Path(path).unlink(missing_ok=True)
"""


@pytest.mark.slow(budget=60, reason="starts real pytest with the installed sandbox plugins")
def test_a_selection_with_no_special_lane_is_collected_once(project: Callable[..., Path]) -> None:
    root = project(a="def test_a():\n    assert True\n")
    (root / "conftest.py").write_text(SESSIONS)
    outcome = _run(root)
    assert outcome.ok
    assert outcome.tests == 1
    assert (root / "sessions").read_text() == "x"


@pytest.mark.slow(budget=90, reason="starts three real pytest stages with the installed sandbox plugins")
def test_lanes_nobody_reported_are_all_run(project: Callable[..., Path]) -> None:
    root = project(a="def test_a():\n    assert True\n")
    (root / "conftest.py").write_text(SESSIONS + UNREPORTED)
    outcome = _run(root)
    assert outcome.ok
    assert [s.name for s in outcome.stages] == ["parallel", "serial", "quarantine"]


@pytest.mark.slow(budget=90, reason="starts real pytest workers with the installed sandbox plugins")
def test_workers_left_to_the_box_are_sized_from_the_test_functions_without_collecting(project: Callable[..., Path]) -> None:
    root = project(a="".join(f"def test_{n}():\n    pass\n" for n in range(400)))
    (root / "conftest.py").write_text(SESSIONS)
    said: list[str] = []
    assert _run(root, workers=None, on_output=said.append).ok
    assert any("for 600 tests" in line for line in said)
    assert (root / "sessions").read_text() == "x"


@pytest.mark.slow(budget=90, reason="starts real pytest workers with the installed sandbox plugins")
def test_workers_report_the_lanes_the_count_and_the_suites_that_passed(project: Callable[..., Path]) -> None:
    root = project(
        a="def test_a():\n    pass\n\ndef test_b():\n    pass\n",
        b="import pytest\n\n@pytest.mark.serial\ndef test_alone():\n    assert False\n\ndef test_c():\n    pass\n",
    )
    outcome = _run(root, "test_a.py", "test_b.py", workers=2)
    assert not outcome.ok
    assert [s.name for s in outcome.stages] == ["parallel", "serial"]
    assert outcome.tests == 4
    assert outcome.passed == ("test_a.py",)


@pytest.mark.slow(budget=90, reason="starts real pytest workers with the installed sandbox plugins")
def test_scenarios_in_feature_files_size_the_pool_too(project: Callable[..., Path]) -> None:
    root = project(a="def test_a():\n    pass\n")
    (root / "many.feature").write_text("Feature: f\n  Scenario Outline: s\n    Examples:\n" + "      | 1 |\n" * 199)
    said: list[str] = []
    assert _run(root, workers=None, on_output=said.append).ok
    assert any("for 201 tests" in line for line in said)


PYTEST_TEST_TIMEOUT_S = 900

SENTINEL_SUITE = """
import threading
from pathlib import Path


def test_first():
    pass


def test_second():
    for _ in range(600):
        if Path("heard").exists():
            return
        threading.Event().wait(0.05)
    raise AssertionError("the first test's progress mark never reached the caller")
"""


@pytest.mark.slow(budget=90, reason="starts real pytest with the installed sandbox plugins")
def test_progress_reaches_the_caller_before_its_line_is_complete(project: Callable[..., Path]) -> None:
    root = project(a=SENTINEL_SUITE)
    heard: list[str] = []

    def hear(text: str) -> None:
        heard.append(text)
        if text.startswith("."):
            (root / "heard").touch()

    outcome = _run(root, on_output=hear, extra=("-p", "no:randomly"))

    assert outcome.ok, "".join(heard)
    assert "..  " in "".join(heard)


def test_a_hung_test_is_named_before_its_stage_is_stopped_and_the_stage_before_the_runner() -> None:
    assert PYTEST_TEST_TIMEOUT_S < run_module.STAGE_IDLE_S < RUNNER_IDLE_S


LAUNCH_PROBE = """
import sys
from pathlib import Path

if "--gate-runner-lane=LANE" in sys.argv:
    Path("launched").touch()
"""


@pytest.mark.parametrize("lane", ["serial", "quarantine"])
@pytest.mark.slow(budget=90, reason="starts real parallel and lane pytest stages against a held serial lease")
def test_serial_lanes_wait_outside_the_process_timeouts_and_announce_the_holder(
    project: Callable[..., Path], capsys: pytest.CaptureFixture[str], lane: str
) -> None:
    folder = project(a=SERIAL_PROBE.replace("LANE", lane).replace("PARENT", str(os.getpid())))
    (folder / "conftest.py").write_text(LAUNCH_PROBE.replace("LANE", lane))
    leases = gate_lease.Leases(folder / "leases")
    waiting = ""
    with ThreadPoolExecutor(max_workers=1) as pool:
        with leases.acquire("serial", gate_lease.OwnLimit(1), label="other project's serial tests"):
            pending = pool.submit(_run, folder)
            for _ in range(600):
                waiting += capsys.readouterr().err
                if "waiting for a serial slot" in waiting:
                    break
                threading.Event().wait(0.1)
            with pytest.raises(FutureTimeoutError):
                pending.result(timeout=2)
            assert not (folder / "launched").exists()
        outcome = pending.result(timeout=60)
    assert outcome.ok
    assert [stage.name for stage in outcome.stages] == ["parallel", lane]
    assert "waiting for a serial slot" in waiting
    assert "other project's serial tests" in waiting
    assert (folder / "launched").exists()
    assert (folder / "ran").read_text() == lane
    assert not leases.holders("serial", gate_lease.OwnLimit(1))


@pytest.mark.parametrize("inherited", ["live", "dead", "bare", "absent"])
@pytest.mark.slow(budget=90, reason="starts real parallel, serial and quarantine pytest stages with inherited lease ownership")
def test_only_a_live_enclosing_serial_stage_waives_the_serial_lease(project: Callable[..., Path], inherited: str) -> None:
    probe = SERIAL_PROBE.replace("PARENT", str(os.getpid()))
    folder = project(a=probe.replace("LANE", "serial"), b=probe.replace("LANE", "quarantine"))
    root = folder / "leases"
    leases = gate_lease.Leases(root)
    marker = {"live": str(os.getpid()), "dead": "999999999", "bare": "1", "absent": ""}[inherited]
    env = {**os.environ, "GATE_RUNNER_SERIAL": marker, "GATE_RUNNER_LEASED": str(os.getpid())}
    if inherited == "live":
        with leases.acquire("serial", gate_lease.OwnLimit(1)):
            outcome = _run(folder, env=env)
    else:
        outcome = _run(folder, env=env)
    assert outcome.ok
    assert [stage.name for stage in outcome.stages] == ["parallel", "serial", "quarantine"]
    assert not leases.holders("serial", gate_lease.OwnLimit(1))


SERIAL_PROBE = """
import os
from pathlib import Path
import pytest
from gate_runner.gate_lease import Leases, OwnLimit

@pytest.mark.LANE
def test_probe():
    assert os.environ["GATE_RUNNER_SERIAL"] == "PARENT"
    assert Leases(Path(os.environ["GATE_LEASE_ROOT"])).holders("serial", OwnLimit(1))
    Path("ran").write_text("LANE", encoding="utf-8")
"""


def test_the_budget_plugin_loads_where_hypothesis_is_not_installed() -> None:
    script = "import sys; sys.modules['hypothesis'] = None; import gate_runner_python.cli_budget"
    done = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr


@pytest.mark.parametrize(("load", "free_gb", "size"), [(0.0, 16, 8), (8.0, 16, 4), (0.0, 7, 4)])
@pytest.mark.slow(budget=60, reason="runs real pytest to observe the release pool's size")
def test_a_release_pool_grows_only_when_cpu_and_memory_are_free(
    project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, load: float, free_gb: int, size: int
) -> None:
    real = os.sysconf
    pages = {"SC_PAGE_SIZE": 1024**2, "SC_AVPHYS_PAGES": free_gb * 1024}

    def sysconf(name: str) -> int:
        return pages[name] if name in pages else real(name)

    monkeypatch.setattr(os, "sysconf", sysconf)
    monkeypatch.setattr(os, "getloadavg", lambda: (load, load, load))
    monkeypatch.setattr(os, "sched_getaffinity", Mock(return_value=set(range(14))), raising=False)
    root = project(a="\n".join(f"def test_{i}():\n    pass\n" for i in range(40)))
    said: list[str] = []
    assert _run(root, workers=4, grow_to=8, on_output=said.append).ok
    assert f"pool: {size} workers" in "".join(said)


@pytest.mark.parametrize(
    "case",
    [(0, None, "other", 7), (33, None, "other", 7), (33, None, "self", 3), (0, 8, "other", 7), (33, 8, "other", 3)],
)
@pytest.mark.slow(budget=60, reason="runs real pytest to observe pool sizing beside a held test lease")
def test_a_pool_shares_cpus_with_another_test_run(
    project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, case: tuple[float, int | None, str, int]
) -> None:
    load, grow_to, owner, size = case
    monkeypatch.setattr(os, "sysconf_names", {"SC_AVPHYS_PAGES": 1})
    monkeypatch.setattr(os, "sysconf", {"SC_PAGE_SIZE": 4096, "SC_AVPHYS_PAGES": 4194304}.__getitem__)
    monkeypatch.setattr(os, "getloadavg", lambda: (load, load, load))
    monkeypatch.setattr(os, "sched_getaffinity", Mock(return_value=set(range(14))), raising=False)
    root = project(a="\n".join(f"def test_{i}():\n    pass\n" for i in range(40)))
    env = {**os.environ, "GATE_TEST_SLOTS": "2", "GATE_RUNNER_TEST_PID": str(os.getpid()) if owner == "self" else "999999999"}
    said: list[str] = []
    with gate_lease.Leases(Path(env["GATE_LEASE_ROOT"])).acquire("tests", gate_lease.OwnLimit(2)):
        assert _run(root, workers=8, grow_to=grow_to, env=env, on_output=said.append).ok
    output = "".join(said)
    assert f"pool: {size} workers" in output
    assert ("fair share 7" in output) == (owner == "other")


@pytest.mark.slow(budget=60, reason="runs real pytest with an unusable lease root to observe the fallback warning")
def test_an_unreadable_pool_lease_folder_warns_and_keeps_load_sizing(project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(os, "sysconf_names", {"SC_AVPHYS_PAGES": 1})
    monkeypatch.setattr(os, "sysconf", {"SC_PAGE_SIZE": 4096, "SC_AVPHYS_PAGES": 4194304}.__getitem__)
    monkeypatch.setattr(os, "getloadavg", lambda: (33.0, 33.0, 33.0))
    monkeypatch.setattr(os, "sched_getaffinity", Mock(return_value=set(range(14))), raising=False)
    root = project(a="\n".join(f"def test_{i}():\n    pass\n" for i in range(40)))
    blocked = root / "blocked"
    blocked.write_text("not a directory")
    said: list[str] = []
    assert _run(root, workers=8, env={**os.environ, "GATE_LEASE_ROOT": str(blocked)}, on_output=said.append).ok
    output = "".join(said)
    assert "pool: 3 workers" in output
    assert "lease folder" in output
    assert str(blocked) in output
