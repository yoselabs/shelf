from __future__ import annotations

import json
from functools import partial
from typing import TYPE_CHECKING

import pytest
from coverage import Coverage
from gate_runner_python.stages import Outcome, Stage, run_tests

from blueprint import gate_units, unit_runner

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo


def test_an_overloaded_unit_keeps_no_coverage_or_pass_receipt(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    passed = tmp_path / "passed"
    unjudged = tmp_path / "unjudged"
    monkeypatch.setenv("GATE_RUNNER_PASSED", str(passed))
    monkeypatch.setenv("GATE_RUNNER_UNJUDGED", str(unjudged))
    config = gate_units.Config((gate_units.Unit("app", ("tests",)),), coverage="coverage")

    def execute(*_args: object, **_kwargs: object) -> Outcome:
        return Outcome((Stage("parallel", 0, 0.0, None),), tests=1, not_judged=("tests/test_app.py::test_used",))

    cache = tmp_path / "cache"
    keys: dict[str, str] = {"app": "a" * unit_runner.KEY_LENGTH}
    cache.mkdir()
    unit_runner.data_file(cache, "app", keys["app"]).write_text("older coverage")
    assert unit_runner.run_units(repo.root, cache, config, ["tests"], [], whole=False, unit_keys=keys, execute=execute) == 0
    assert not passed.exists()
    assert not unit_runner.data_file(cache, "app", keys["app"]).exists()
    assert unjudged.read_text()


def test_a_unit_with_tests_rerun_after_a_cut_off_keeps_no_coverage_or_pass(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    passed = tmp_path / "passed"
    monkeypatch.setenv("GATE_RUNNER_PASSED", str(passed))
    config = gate_units.Config((gate_units.Unit("app", ("tests",)),), coverage="coverage")

    def execute(*_args: object, **_kwargs: object) -> Outcome:
        return Outcome((Stage("parallel", 0, 0.0, None),), tests=1, recovered=("tests/test_app.py::test_used",))

    cache = tmp_path / "cache"
    keys: dict[str, str] = {"app": "a" * unit_runner.KEY_LENGTH}
    cache.mkdir()
    unit_runner.data_file(cache, "app", keys["app"]).write_text("older coverage")
    assert unit_runner.run_units(repo.root, cache, config, ["tests"], [], whole=False, unit_keys=keys, execute=execute) == 1
    assert not passed.exists()
    assert not unit_runner.data_file(cache, "app", keys["app"]).exists()
    assert "coverage is incomplete" in capfd.readouterr().err


@pytest.mark.parametrize("mode", ["coverage", "pytest-cov"])
def test_a_release_unit_without_test_files_is_green(repo: Repo, tmp_path: Path, mode: str) -> None:
    repo.write("tests/helper.py", "VALUE = 1\n")
    repo.write("app/__init__.py", "VALUE = 1\n")
    repo.write("pyproject.toml", '[project]\nname="app"\nversion="0"\n[tool.coverage.run]\nsource=["app"]\n')
    config = gate_units.Config((gate_units.Unit("app", ("tests",)),), coverage=mode, floor=0)
    assert (
        unit_runner.run_units(
            repo.root, tmp_path / "coverage", config, ["tests"], [], whole=True, unit_keys={"app": "a" * unit_runner.KEY_LENGTH}
        )
        == 0
    )


@pytest.mark.parametrize("case", [("coverage", False), ("coverage", True), ("pytest-cov", False), ("pytest-cov", True)])
def test_empty_selection_cannot_cache_coverage_or_a_suite_pass(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str], case: tuple[str, bool]
) -> None:
    mode, whole = case
    repo.write("tests/test_app.py", "def test_broken():\n    assert False\n")
    repo.write("app/__init__.py", "VALUE = 1\n")
    repo.write(
        "pyproject.toml",
        '[project]\nname="app"\nversion="0"\n[tool.pytest.ini_options]\naddopts="-k no_such_test"\n[tool.coverage.run]\nsource=["app"]\n',
    )
    passed = tmp_path / "passed"
    monkeypatch.setenv("GATE_RUNNER_PASSED", str(passed))
    cache = tmp_path / "coverage"
    key = "a" * unit_runner.KEY_LENGTH
    config = gate_units.Config((gate_units.Unit("app", ("tests",)),), coverage=mode, floor=0)
    assert unit_runner.run_units(repo.root, cache, config, ["tests"], [], whole=whole, unit_keys={"app": key}) == 1
    assert not unit_runner.data_file(cache, "app", key).exists()
    assert not passed.exists() or passed.read_text() == ""
    captured = capfd.readouterr()
    assert "test files but selected zero tests" in captured.out + captured.err


@pytest.mark.parametrize("mode", ["coverage", "pytest-cov"])
@pytest.mark.parametrize("subprocesses", [False, True])
def test_worker_coverage_matches_serial_with_subprocesses_and_lanes(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str, *, subprocesses: bool
) -> None:
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.setenv("PYTEST_PLUGINS", "pytest_cov,xdist.plugin")
    monkeypatch.setenv("GATE_LEASE_ROOT", str(tmp_path / "leases"))
    monkeypatch.delenv("GATE_RUNNER_POOL_CLAIM", raising=False)
    idle_machine = partial(run_tests, activity=lambda _cache: 0.0)
    repo.write(
        "pyproject.toml",
        '[project]\nname="app"\nversion="0"\n[tool.pytest.ini_options]\nmarkers=["serial", "quarantine"]\n'
        '[tool.coverage.run]\nsource=["app"]\nbranch=true\n' + ('patch=["subprocess"]\n' if subprocesses else ""),
    )
    repo.write("app/__init__.py", "")
    repo.write("app/code.py", "def used(x):\n    if x:\n        return 1\n    return 2\n\ndef missed():\n    return 3\n")
    repo.write(
        "tests/test_app.py",
        "import os, subprocess, sys\nimport pytest\nfrom app.code import used\n"
        + "\n".join(f"def test_used_{i}():\n    assert used(True) == 1\n" for i in range(36))
        + "\ndef test_child():\n"
        "    subprocess.run([sys.executable, '-c', 'from app.code import used; assert used(False) == 2'], check=True)\n"
        + "\n@pytest.mark.serial\ndef test_serial(request):\n    assert not hasattr(request.config, 'workerinput')\n"
        + "\n@pytest.mark.quarantine\ndef test_quarantine(request):\n    assert not hasattr(request.config, 'workerinput')\n"
        + "\ndef test_pool(request):\n    assert hasattr(request.config, 'workerinput') == (os.environ['EXPECTED_POOL'] == '2')\n",
    )
    keys: dict[str, str] = {"app": "a" * unit_runner.KEY_LENGTH}
    reports = []
    for workers in (2, 1):
        repo.write(".config/blueprint.toml", f"[test]\nworkers={workers}\n")
        monkeypatch.setenv("EXPECTED_POOL", str(workers))
        config = gate_units.Config((gate_units.Unit("app", ("tests",)),), coverage=mode, floor=60)
        cache = tmp_path / f"cache-{workers}"
        assert unit_runner.run_units(repo.root, cache, config, ["tests"], [], whole=False, unit_keys=keys, execute=idle_machine) == 0
        data = unit_runner.data_file(cache, "app", keys["app"])
        assert data.is_file()
        output = tmp_path / f"report-{workers}.json"
        with monkeypatch.context() as reporting:
            reporting.chdir(repo.root)
            coverage = Coverage(data_file=str(data), config_file="pyproject.toml")
            coverage.load()
            coverage.json_report(outfile=str(output))
        reports.append(json.loads(output.read_text())["files"])
        assert unit_runner.combine(repo.root, cache, config, keys) == 0
        assert unit_runner.combine(repo.root, cache, gate_units.Config(config.units, coverage=mode, floor=100), keys) == 1
    assert reports[0] == reports[1]
    assert reports[0]["app/code.py"]["executed_lines"] == ([1, 2, 3, 4, 6] if subprocesses else [1, 2, 3, 6])


@pytest.mark.parametrize("declared", [False, True])
@pytest.mark.parametrize("mode", ["coverage", "pytest-cov"])
def test_cpu_retry_keeps_worker_coverage_and_awards_the_unit(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str, *, declared: bool
) -> None:
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.setenv("PYTEST_PLUGINS", "pytest_cov,xdist.plugin")
    passed = tmp_path / "passed"
    monkeypatch.setenv("GATE_RUNNER_PASSED", str(passed))
    repo.write(
        "pyproject.toml",
        '[project]\nname="app"\nversion="0"\n[tool.pytest.ini_options]\ntest_budget_s="10"\n'
        '[tool.coverage.run]\nsource=["app"]\n' + ('patch=["subprocess"]\n' if declared else ""),
    )
    repo.write("app/__init__.py", "def used():\n    return 1\n")
    repo.write(
        "conftest.py",
        "import pytest\nfrom gate_runner.machine_load import QuietMachine\n"
        "from gate_runner.cpu_activity import CpuActivity\n"
        "from gate_runner_python.cli_budget import BudgetReruns\n"
        "@pytest.hookimpl(trylast=True)\n"
        "def pytest_configure(config):\n"
        "    cost = 1. if config.getoption('--gate-budget-rerun', default=False) else 11.\n"
        "    config.pluginmanager.unregister(name='gate-budget-reruns')\n"
        "    readings = iter([CpuActivity(0, 0, 0, 4), CpuActivity(0, 10, 0, 4)])\n"
        "    machine = QuietMachine(lambda: False, read=readings.__next__)\n"
        "    reruns = BudgetReruns(config, machine=machine, cpu_seconds=iter([0., cost]).__next__)\n"
        "    config.pluginmanager.register(reruns, 'gate-budget-reruns')\n",
    )
    repo.write(
        "tests/test_app.py",
        "import os, sys\nfrom app import used\n"
        "def test_used(request):\n"
        "    assert used() == 1\n"
        "    if request.config.getoption('--gate-budget-rerun', default=False):\n"
        "        assert not hasattr(request.config, 'workerinput')\n"
        "        assert sys.gettrace() is None\n"
        "        assert not any(k.startswith('COVERAGE_') for k in os.environ)\n",
    )
    config = gate_units.Config((gate_units.Unit("app", ("tests",)),), coverage=mode, floor=100, pytest_args=("-n", "2"))
    keys: dict[str, str] = {"app": "a" * unit_runner.KEY_LENGTH}
    cache = tmp_path / "cache"
    assert unit_runner.run_units(repo.root, cache, config, ["tests"], [], whole=False, unit_keys=keys) == 0
    assert passed.read_text() == "tests\n"
    assert unit_runner.combine(repo.root, cache, config, keys) == 0


@pytest.mark.parametrize("declared", [False, True])
def test_environment_selection_keeps_no_coverage_or_suite_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, declared: bool
) -> None:
    passed, failed = tmp_path / "passed", tmp_path / "failed.json"
    monkeypatch.setenv("GATE_RUNNER_PASSED", str(passed))
    monkeypatch.setenv("GATE_RUNNER_FAILURES", str(failed))
    monkeypatch.setenv("COVERAGE_PROCESS_CONFIG", "parent configuration")
    monkeypatch.setenv("COVERAGE_PROCESS_START", "parent.coveragerc")
    monkeypatch.setenv("PYTEST_ADDOPTS", "" if declared else "-k one_test")
    config = gate_units.Config(
        (gate_units.Unit("app", ("tests",)),), coverage="coverage", env={"PYTEST_ADDOPTS": "-k one_test"} if declared else {}
    )
    seen: list[list[str]] = []

    def execute(_paths: tuple[str, ...], *, extra: list[str], env: dict[str, str], **_kwargs: object) -> Outcome:
        assert "COVERAGE_PROCESS_CONFIG" not in env
        assert "COVERAGE_PROCESS_START" not in env
        assert env["COVERAGE_GATE_WORKERS"] == "1"
        assert env["COVERAGE_FILE"].startswith(str(cache))
        seen.append(extra)
        return Outcome((Stage("parallel", 0, 0, None),), tests=1)

    cache = tmp_path / "cache"
    assert unit_runner.run_units(tmp_path, cache, config, ["tests"], [], whole=True, unit_keys={"app": "a" * 32}, execute=execute) == 0
    assert len(seen) == 1
    assert not list(cache.glob("*.cov"))
    assert not passed.exists()
    assert not failed.exists()


@pytest.mark.parametrize("mode", ["coverage", "pytest-cov"])
def test_unreadable_subprocess_data_is_named_and_cannot_increase_coverage(
    repo: Repo, tmp_path: Path, capfd: pytest.CaptureFixture[str], mode: str
) -> None:
    repo.write(
        "pyproject.toml",
        '[project]\nname = "app"\nversion = "0"\n[tool.coverage.run]\nsource = ["app"]\nparallel = true\n',
    )
    repo.write("app/__init__.py", "")
    repo.write("app/code.py", "def used():\n    return 1\n\ndef missed():\n    return 2\n")
    repo.write(
        "tests/test_app.py",
        "import os\nimport subprocess\nimport sys\nfrom app.code import used\n\n"
        "def test_used():\n"
        "    assert used() == 1\n"
        "    subprocess.run([sys.executable, '-c', "
        "\"import os; from pathlib import Path; Path(os.environ['COVERAGE_FILE'] + '.broken-child').write_bytes(b'broken')\"], "
        "check=True)\n",
    )
    config = gate_units.Config((gate_units.Unit("app", ("tests",)),), coverage=mode, floor=50)
    cache = tmp_path / "cache"
    keys: dict[str, str] = {"app": "a" * unit_runner.KEY_LENGTH}
    assert unit_runner.run_units(repo.root, cache, config, ["tests"], [], whole=True, unit_keys=keys) == 0
    captured = capfd.readouterr()
    assert "broken-child" in captured.out + captured.err
    assert unit_runner.combine(repo.root, cache, config, keys) == 0
    strict = gate_units.Config(config.units, coverage=mode, floor=100)
    assert unit_runner.combine(repo.root, cache, strict, keys) == 1


def test_a_unit_with_only_unreadable_data_fails(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    config = gate_units.Config((gate_units.Unit("app", ("tests",)),), coverage="coverage", floor=0)
    keys: dict[str, str] = {"app": "a" * unit_runner.KEY_LENGTH}
    broken = unit_runner.data_file(tmp_path, "app", keys["app"])
    broken.write_bytes(b"broken")
    assert unit_runner.combine(tmp_path, tmp_path, config, keys) == 1
    captured = capfd.readouterr()
    assert str(broken) in captured.out + captured.err


def test_an_unreadable_cached_unit_cannot_be_omitted(repo: Repo, tmp_path: Path) -> None:
    repo.write("tests/test_app.py", "def test_app():\n    assert 1 + 1 == 2\n")
    cache = tmp_path / "cache"
    config = gate_units.Config((gate_units.Unit("app", ("tests",)),), coverage="coverage", floor=0)
    keys: dict[str, str] = {"app": "a" * unit_runner.KEY_LENGTH}
    assert unit_runner.run_units(repo.root, cache, config, ["tests"], [], whole=True, unit_keys=keys) == 0
    config = gate_units.Config((*config.units, gate_units.Unit("other", ("other",))), coverage="coverage", floor=0)
    keys["other"] = "b" * unit_runner.KEY_LENGTH
    unit_runner.data_file(cache, "other", keys["other"]).write_bytes(b"broken")
    assert unit_runner.combine(repo.root, cache, config, keys) == 1
