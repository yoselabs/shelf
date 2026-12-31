from __future__ import annotations

import getpass
from pathlib import Path

import pytest

_BURN = r"""
import time
import subprocess
import sys
import pytest

def burn(seconds):
    end = time.process_time() + seconds
    while time.process_time() < end:
        pass

def test_over():
    burn(0.3)

@pytest.mark.slow(budget=5, reason="measured")
def test_over_with_its_own_budget():
    burn(0.3)

def test_child_cpu():
    subprocess.run(
        [sys.executable, "-c", "import time; end = time.process_time() + .3\nwhile time.process_time() < end: pass"],
        check=True, timeout=10,
    )

def test_under():
    pass

def test_a_wait_costs_no_cpu():
    time.sleep(0.5)
"""


@pytest.fixture
def small_budget(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[1]))
    pytester.makeini("[pytest]\ntest_budget_s = 0.1\n")
    pytester.makeconftest(
        "import pytest\n"
        "from gate_runner.machine_load import QuietMachine\n"
        "from gate_runner.cpu_activity import CpuActivity\n"
        "from gate_runner_python.cli_budget import BudgetReruns\n"
        "@pytest.hookimpl(trylast=True)\n"
        "def pytest_configure(config):\n"
        "    config.pluginmanager.unregister(name='gate-budget-reruns')\n"
        "    readings = iter([CpuActivity(0, 0, 0, 4), CpuActivity(0, 10, 0, 4)] * 10)\n"
        "    machine = QuietMachine(lambda: False, read=readings.__next__)\n"
        "    config.pluginmanager.register(BudgetReruns(config, machine=machine), 'gate-budget-reruns')\n"
    )


@pytest.mark.parametrize("strict", [False, True])
def test_over_budget_tests_fail_after_one_isolated_rerun(
    pytester: pytest.Pytester, small_budget: None, monkeypatch: pytest.MonkeyPatch, *, strict: bool
) -> None:
    monkeypatch.setenv("GATE_TEST_BUDGET", "strict" if strict else "warn")
    pytester.makepyfile(_BURN)
    result = pytester.runpytest_inprocess("-p", "tools.test_budget.test_budget")
    result.assert_outcomes(passed=2, failed=3)
    assert result.ret == 1
    result.stdout.fnmatch_lines(["*test_over*over its time budget*of CPU against 0.1s*"])


@pytest.mark.parametrize("case", [(False, 15, 1, 0), (True, 15, 0, 1), (True, 21, 1, 0), (True, 5, 0, 0)])
def test_the_repo_budget_judges_the_whole_rerun_and_names_unjudged_cpu(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, case: tuple[bool, float, int, int]
) -> None:
    busy, cost, failed, pending = case
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[1]))
    notes = pytester.path / "unjudged"
    monkeypatch.setenv("GATE_RUNNER_UNJUDGED", str(notes))
    pytester.makeini("[pytest]\ntest_budget_s = 10\n")
    pytester.makeconftest(
        "import pytest\n"
        "from gate_runner.cpu_activity import CpuActivity\n"
        "from gate_runner.machine_load import QuietMachine\n"
        "from gate_runner_python.cli_budget import BudgetReruns\n"
        "@pytest.hookimpl(trylast=True)\n"
        "def pytest_configure(config):\n"
        "    config.pluginmanager.unregister(name='gate-budget-reruns')\n"
        "    retry = config.getoption('--gate-budget-rerun', default=False)\n"
        f"    cpu = iter([0., {cost} if retry else 15.])\n"
        f"    readings = iter([CpuActivity(0, 0, 0, 4), CpuActivity({40 if busy else 0}, 10, 0, 4)])\n"
        "    machine = QuietMachine(lambda: False, read=readings.__next__)\n"
        "    config.pluginmanager.register(BudgetReruns(config, machine=machine, cpu_seconds=cpu.__next__), 'gate-budget-reruns')\n"
    )
    pytester.makepyfile("def test_costly():\n    pass\n")
    result = pytester.runpytest_inprocess("-p", "tools.test_budget.test_budget")
    assert result.ret == failed
    if pending:
        note = "test_costly: not judged: machine overloaded; 15.0s of CPU against 10s"
        assert note in result.stdout.str()
        assert note in notes.read_text()
    else:
        assert not notes.exists()
    if cost > 20:
        assert "over twice the limit" in result.stdout.str()


def test_the_budget_is_not_charged_to_a_test_that_fails_for_its_own_reason(pytester: pytest.Pytester, small_budget: None) -> None:
    burn = "import time\n\ndef test_broken():\n    end = time.process_time() + 0.3\n    while time.process_time() < end:\n        pass\n"
    pytester.makepyfile(burn + "    assert False, 'its own failure'\n")
    result = pytester.runpytest_inprocess("-p", "tools.test_budget.test_budget")
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*its own failure*"])


def test_an_over_budget_failure_names_a_bloated_pytest_temp_base(
    pytester: pytest.Pytester, small_budget: None, tmp_path: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = tmp_path / f"pytest-of-{getpass.getuser()}" / "pytest-1"  # type: ignore[operator]
    base.mkdir(parents=True)
    for i in range(30):
        (base / f"f{i}").write_text("")
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setenv("BLUEPRINT_PYTEST_TEMP_FILES", "10")
    pytester.makepyfile(_BURN)
    result = pytester.runpytest_inprocess("-p", "tools.test_budget.test_budget")
    result.stdout.fnmatch_lines(["*pytest-of-*holds over 10 files*rm -rf*"])
