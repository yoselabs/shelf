from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.__main__ import main

from blueprint import config, gate_test, release_coverage, unit_runner

if TYPE_CHECKING:
    from collections.abc import Callable

    from blueprint.gate_test import Execute
    from blueprint.testing import Repo


@pytest.mark.parametrize(("whole", "disabled"), [(False, False), (False, True), (True, False), (True, True)])
def test_only_the_normal_gate_stops_at_the_first_test_failure(tmp_path: Path, *, whole: bool, disabled: bool) -> None:
    (tmp_path / "packages/a").mkdir(parents=True)
    (tmp_path / "packages/a/pyproject.toml").write_text('[project]\nname = "a"\n')
    commands: list[list[str]] = []

    def execute(cmd: list[str], **_kwargs: object) -> tuple[int, str]:
        commands.append(cmd)
        return 0, "packages/a/tests\tk1\n"

    env = {"GATE_TEST_FAIL_FAST": "0"} if disabled else {}
    assert gate_test.run(tmp_path, env=env, receipts=None, lease_root=None, whole=whole, execute=execute) == 0
    assert any("--maxfail=1" in word for cmd in commands for word in cmd) is not (whole or disabled)
    assert any("--maxfail=0" in word for cmd in commands for word in cmd) is (whole or disabled)


def test_a_workspace_repo_plans_with_the_adapter_and_runs_what_the_plan_names(repo: Repo) -> None:
    repo.write("packages/a/pyproject.toml", '[project]\nname = "a"\n')
    plan, test = gate_test.commands(repo.root, whole=False, receipts=None, lease_root=None, pytest_args="")
    assert plan is not None
    assert plan[-3:] == ["plan", "--explain", "--plan"]
    assert test[1:4] == ["-m", "gate_runner", "test"]
    assert test[test.index("--") + 1 :][1:4] == ["-m", "gate_runner_python", "run"]


def test_a_repo_without_packages_runs_its_whole_suite_as_one_unit(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "x"\n')
    plan, test = gate_test.commands(repo.root, whole=False, receipts=None, lease_root=None, pytest_args="--cov")
    assert plan is None
    assert gate_test.whole_suite_plan() == "tests\t\n"
    assert test[test.index("--") + 1 :][-1] == "--pytest-args=--cov"


def test_receipts_and_lease_root_pass_through_to_gate_runner(repo: Repo, tmp_path: Path) -> None:
    _, test = gate_test.commands(repo.root, whole=False, receipts=tmp_path / "r.json", lease_root=tmp_path / "leases", pytest_args="")
    assert test[test.index("--receipts") + 1] == str(tmp_path / "r.json")
    assert test[test.index("--lease-root") + 1] == str(tmp_path / "leases")


def test_run_pipes_the_plan_into_the_test_command_and_returns_its_exit_code(repo: Repo) -> None:
    repo.write("packages/a/pyproject.toml", '[project]\nname = "a"\n')
    seen: list[tuple[list[str], str | None]] = []

    def fake(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        seen.append((cmd, stdin))
        return 0, "packages/a/tests\tk1\n" if stdin is None else ""

    assert gate_test.run(repo.root, whole=False, receipts=None, lease_root=None, pytest_args="", execute=fake, env=repo.env) == 0
    assert seen[0][1] is None
    assert str(seen[1][1]).startswith("packages/a/tests\tk1-")


def test_a_failing_plan_is_not_a_pass(repo: Repo) -> None:
    repo.write("packages/a/pyproject.toml", '[project]\nname = "a"\n')

    def fake(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        return 3, ""

    assert gate_test.run(repo.root, whole=False, receipts=None, lease_root=None, pytest_args="", execute=fake, env=repo.env) == 3


@pytest.mark.parametrize(("whole", "background", "expected"), [(True, "0", "1"), (False, "1", "1"), (False, "0", "0")])
def test_release_tests_reserve_the_interactive_slot(repo: Repo, background: str, expected: str, *, whole: bool) -> None:
    repo.write("pyproject.toml", '[project]\nname = "x"\n')

    def execute(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        assert env["GATE_BACKGROUND"] == expected
        return 0, ""

    assert (
        gate_test.run(
            repo.root,
            whole=whole,
            receipts=None,
            lease_root=None,
            pytest_args="",
            execute=execute,
            env={**repo.env, "GATE_BACKGROUND": background},
        )
        == 0
    )


def test_an_override_run_of_a_workspace_writes_no_receipts(repo: Repo) -> None:
    repo.write("packages/a/pyproject.toml", '[project]\nname = "a"\n')
    seen: list[str | None] = []

    def fake(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        seen.append(stdin)
        return 0, "packages/a/tests\tk1\npackages/b/tests\tk2\n" if stdin is None else ""

    assert gate_test.run(repo.root, whole=False, receipts=None, lease_root=None, pytest_args="-m slow", execute=fake, env=repo.env) == 0
    assert seen[1] == "packages/a/tests\t\npackages/b/tests\t\n"


def test_a_normal_run_keeps_the_plans_keys(repo: Repo) -> None:
    repo.write("packages/a/pyproject.toml", '[project]\nname = "a"\n')
    seen: list[str | None] = []

    def fake(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        seen.append(stdin)
        return 0, "packages/a/tests\tk1\n" if stdin is None else ""

    gate_test.run(repo.root, whole=False, receipts=None, lease_root=None, pytest_args=None, execute=fake, env=repo.env)
    assert str(seen[1]).startswith("packages/a/tests\tk1-")


def test_the_rest_of_the_command_line_after_two_dashes_is_the_pytest_arguments(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    import shlex  # noqa: PLC0415

    seen: dict[str, object] = {}
    monkeypatch.setattr(gate_test, "run", lambda *a, **kw: seen.update(kw) or 0)
    assert main(["gate", "test", "--repo", str(repo.root), "--", "-m", "slow and not net", "-k", "x"]) == 0
    assert shlex.split(str(seen["pytest_args"])) == ["-m", "slow and not net", "-k", "x"]
    seen.clear()
    assert main(["gate", "test", "--repo", str(repo.root)]) == 0
    assert seen["pytest_args"] is None


def test_the_rendered_python_recipes_hand_their_arguments_to_blueprint_unsplit() -> None:
    from blueprint import render  # noqa: PLC0415

    text = (render._TEMPLATES / "python.just").read_text()
    for recipe, verb in (("test", "test"), ("test-all", "test-all")):
        block = text.split(f"\n{recipe} *args:\n", 1)[1].split("\n\n", 1)[0]
        assert f'uv run blueprint gate {verb} -- "$@"' in block
        assert "[positional-arguments]" in text.split(f"\n{recipe} *args:\n", 1)[0].rsplit("\n\n", 1)[1]


_WORKSPACE = '[project]\nname = "x"\n'


def _fake(seen: list[tuple[list[str], str | None]], *, plan: str = "packages/a/tests\tk1\n", fail: str = "") -> Execute:
    def fake(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        seen.append((cmd, stdin))
        if fail and fail in cmd:
            return 1, ""
        return 0, plan if stdin is None else ""

    return fake


def _whole(repo: Repo, seen: list[tuple[list[str], str | None]], *, plan: str = "packages/a/tests\tk1\n", fail: str = "") -> int:
    return gate_test.run(repo.root, receipts=None, lease_root=None, execute=_fake(seen, plan=plan, fail=fail), env=repo.env, whole=True)


def _runner_args(seen: list[tuple[list[str], str | None]]) -> str:
    cmd = next(c for c, stdin in seen if stdin is not None and "gate_runner" in c)
    return next(a for a in cmd if a.startswith("--pytest-args="))


def test_test_all_plans_every_suite_of_a_workspace_and_ignores_receipts(repo: Repo) -> None:
    repo.write("packages/a/pyproject.toml", _WORKSPACE)
    seen: list[tuple[list[str], str | None]] = []
    assert _whole(repo, seen, plan="tests\t\npackages/a/tests\tk1\n") == 0
    assert "--all" in seen[0][0]
    assert seen[1][1] == "tests\t\npackages/a/tests\t\n"


def test_release_retries_keep_planner_keys_and_coverage_in_their_own_chain(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(release_coverage, "clean_head", lambda repo: "a" * 40)
    repo.write("packages/a/pyproject.toml", _WORKSPACE)
    repo.write("pyproject.toml", _WORKSPACE + "[tool.blueprint.test]\nfloor = 80\n")
    env = {**repo.env, "BLUEPRINT_RELEASE_CHAIN": "blueprint-v0.51.0"}
    seen: list[tuple[list[str], str | None, dict[str, str]]] = []

    def execute(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        seen.append((cmd, stdin, env))
        if stdin is None:
            return 0, "tests\t\npackages/a/tests\tk1\n"
        if "gate_runner" in cmd:
            Path(env["COVERAGE_FILE"]).write_text("kept", encoding="utf-8")
            return 1, ""
        return 0, ""

    for _ in range(2):
        assert gate_test.run(repo.root, env=env, receipts=repo.root / "everyday.json", lease_root=None, whole=True, execute=execute) == 1
    runs = [(cmd, plan, child) for cmd, plan, child in seen if "gate_runner" in cmd]
    assert len(runs) == 2
    for cmd, plan, child in runs:
        assert plan is not None
        assert plan.splitlines()[0] == "tests\t"
        assert plan.splitlines()[1].startswith("packages/a/tests\tk1-")
        receipt = Path(cmd[cmd.index("--receipts") + 1])
        assert receipt.is_relative_to(repo.root / ".blueprint-replay" / "blueprint-v0.51.0")
        assert Path(child["COVERAGE_FILE"]).parent == receipt.parent
        assert child["GATE_TEST_BUDGET"] == "strict"
        assert "--gate-runner-skip-long" not in " ".join(cmd)
        assert "--cov-append" in " ".join(cmd)
    assert runs[0][2]["COVERAGE_FILE"] == runs[1][2]["COVERAGE_FILE"]
    assert Path(runs[0][2]["COVERAGE_FILE"]).read_text(encoding="utf-8") == "kept"


@pytest.mark.parametrize("change", ["version", "python", "tool", "plugins", "missing-coverage"])
def test_release_receipts_cannot_outlive_their_runtime_or_coverage(repo: Repo, monkeypatch: pytest.MonkeyPatch, change: str) -> None:
    monkeypatch.setattr(release_coverage, "clean_head", lambda repo: "a" * 40)
    repo.write("packages/a/pyproject.toml", _WORKSPACE)
    repo.write("pyproject.toml", _WORKSPACE + "[tool.blueprint.test]\nfloor = 80\n")
    env = {**repo.env, "BLUEPRINT_RELEASE_CHAIN": "blueprint-v0.51.0"}
    receipts: list[Path] = []

    def execute(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        if stdin is None:
            return 0, "packages/a/tests\tk1\n"
        if "gate_runner" in cmd:
            receipt = Path(cmd[cmd.index("--receipts") + 1])
            assert not receipt.exists() or json.loads(receipt.read_text(encoding="utf-8")) == {}
            receipt.write_text("{}", encoding="utf-8")
            Path(env["COVERAGE_FILE"]).write_text("data", encoding="utf-8")
            receipts.append(receipt)
        return 0, ""

    assert gate_test.run(repo.root, env=env, receipts=None, lease_root=None, whole=True, execute=execute) == 0
    if change == "version":
        env["BLUEPRINT_RELEASE_CHAIN"] = "blueprint-v0.52.0"
    elif change == "python":
        monkeypatch.setattr(sys, "version", "changed")
    elif change == "tool":
        monkeypatch.setattr(gate_test.metadata, "version", lambda name: "changed")
    elif change == "plugins":
        env["PYTEST_PLUGINS"] = "changed"
    else:
        (receipts[0].parent / "coverage").unlink()
    assert gate_test.run(repo.root, env=env, receipts=None, lease_root=None, whole=True, execute=execute) == 0
    assert (receipts[0] == receipts[1]) is (change == "missing-coverage")


def test_a_release_marker_cannot_make_filtered_tests_reusable(repo: Repo) -> None:
    repo.write("packages/a/pyproject.toml", _WORKSPACE)
    seen: list[tuple[list[str], str | None]] = []
    assert (
        gate_test.run(
            repo.root,
            env={**repo.env, "BLUEPRINT_RELEASE_CHAIN": "blueprint-v0.51.0"},
            receipts=None,
            lease_root=None,
            whole=True,
            pytest_args="-k one",
            execute=_fake(seen),
        )
        == 0
    )
    assert seen[1][1] == "packages/a/tests\t\n"
    assert not (repo.root / ".blueprint-replay").exists()


@pytest.mark.parametrize("full_pass", [False, True])
def test_changed_commit_never_reports_old_or_partial_coverage(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], *, full_pass: bool
) -> None:
    repo.write("packages/a/pyproject.toml", _WORKSPACE)
    repo.write("pyproject.toml", _WORKSPACE + "[tool.blueprint.test]\nfloor = 80\n")
    head = "a" * 40
    monkeypatch.setattr(release_coverage, "clean_head", lambda repo: head)
    env = {**repo.env, "BLUEPRINT_RELEASE_CHAIN": "blueprint-v0.51.0"}
    data: list[Path] = []
    reports: list[Path] = []

    def execute(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        if stdin is None:
            return 0, "packages/a/tests\tk1\n"
        coverage = Path(env["COVERAGE_FILE"])
        if "gate_runner" in cmd:
            receipt = Path(cmd[cmd.index("--receipts") + 1])
            before = json.loads(receipt.read_text(encoding="utf-8"))
            if data:
                assert bool(before.get("receipts")) is full_pass
                assert not coverage.exists()
            assert stdin is not None
            key = stdin.strip().split("\t")[1]
            receipt.write_text(json.dumps({"receipts": {"packages/a/tests": [key]}}), encoding="utf-8")
            coverage.write_text(head, encoding="utf-8")
            data.append(coverage)
            return (0 if full_pass or len(data) > 1 else 1), ""
        reports.append(coverage)
        return 0, ""

    assert gate_test.run(repo.root, env=env, receipts=None, lease_root=None, whole=True, execute=execute) == (0 if full_pass else 1)
    head = "b" * 40
    assert gate_test.run(repo.root, env=env, receipts=None, lease_root=None, whole=True, execute=execute) == 0
    assert data[0] != data[1]
    assert data[0].read_text(encoding="utf-8") == "a" * 40
    assert reports == [data[0] if full_pass else data[1]]
    assert ("coverage incomplete" in capsys.readouterr().out) is full_pass


def test_a_dirty_release_cannot_reuse_receipts_or_failed_nodes(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    repo.write("packages/a/pyproject.toml", _WORKSPACE)
    monkeypatch.setattr(release_coverage, "clean_head", lambda repo: None)
    seen: list[tuple[list[str], str | None]] = []
    env = {**repo.env, "BLUEPRINT_RELEASE_CHAIN": "blueprint-v0.51.0"}
    assert gate_test.run(repo.root, env=env, receipts=None, lease_root=None, whole=True, execute=_fake(seen)) == 0
    assert seen[1][1] == "packages/a/tests\t\n"
    assert not (repo.root / ".blueprint-replay").exists()


def test_test_all_runs_the_marks_the_per_commit_run_skips(repo: Repo) -> None:
    repo.write("pyproject.toml", _WORKSPACE + '[tool.blueprint.test]\nmarks = "not slow"\n')
    seen: list[tuple[list[str], str | None]] = []
    assert _whole(repo, seen) == 0
    assert "not slow" not in _runner_args(seen)
    seen.clear()
    assert gate_test.run(repo.root, whole=False, receipts=None, lease_root=None, execute=_fake(seen), env=repo.env) == 0
    assert "not slow" in _runner_args(seen)


@pytest.mark.parametrize("workspace", [False, True])
def test_long_is_excluded_from_both_default_passes_but_explicit_and_release_runs_include_it(repo: Repo, *, workspace: bool) -> None:
    repo.write("pyproject.toml", _SLOW)
    if workspace:
        repo.write("packages/a/pyproject.toml", _WORKSPACE)
    else:
        repo.write("pyproject.toml", _SLOW + '[tool.blueprint.test.units.a]\npaths = ["tests/a"]\n')
        repo.write("tests/a/test_a.py", "def test_a():\n    pass\n")
    seen: list[tuple[list[str], str | None]] = []
    assert gate_test.run(repo.root, whole=False, receipts=None, lease_root=None, execute=_fake(seen), env=repo.env) == 0
    normal, slow = _tests(seen)
    assert "--gate-runner-skip-long" in " ".join(normal[0])
    assert "--gate-runner-skip-long" in " ".join(slow[0])
    default_plan = normal[1]
    seen.clear()
    assert (
        gate_test.run(repo.root, whole=False, receipts=None, lease_root=None, pytest_args="-m long", execute=_fake(seen), env=repo.env) == 0
    )
    [(explicit, plan)] = _tests(seen)
    assert "-m long" in " ".join(explicit)
    assert plan != default_plan
    assert all(not line.partition("\t")[2] for line in str(plan).splitlines())
    seen.clear()
    assert _whole(repo, seen) == 0
    assert "--gate-runner-skip-long" not in _runner_args(seen)


def _long_unit(repo: Repo, coverage: str) -> None:
    repo.write(
        "pyproject.toml",
        _WORKSPACE
        + "[tool.blueprint.test]\n"
        + f'coverage = "{coverage}"\n'
        + ('pytest-args = ["-p", "pytest_cov"]\n' if coverage == "pytest-cov" else "")
        + '[tool.blueprint.test.units.a]\npaths = ["tests/a"]\n'
        + '[tool.pytest.ini_options]\naddopts = "--strict-markers"\nmarkers = ["long: opt in", "slow: seconds"]\n',
    )
    repo.write("src/app/__init__.py", "")
    repo.write("src/app/value.py", "VALUE = 1\n")
    repo.write("conftest.py", "import sys\nsys.path.insert(0, 'src')\n")
    body = (
        "from pathlib import Path\nimport pytest\nfrom app.value import VALUE\n"
        "def test_regular():\n    assert VALUE == 1\n    with Path('runs').open('a') as log:\n        log.write('n')\n"
        "@pytest.mark.slow\ndef test_slow():\n    with Path('runs').open('a') as log:\n        log.write('s')\n"
        "@pytest.mark.long\ndef test_long():\n    with Path('runs').open('a') as log:\n        log.write('l')\n"
        "@pytest.mark.long\n@pytest.mark.slow\ndef test_both():\n"
        "    with Path('runs').open('a') as log:\n        log.write('b')\n"
    )
    repo.write("tests/a/test_a.py", body)


def _run_long_unit(repo: Repo, args: str | None = None, *, whole: bool = False) -> int:
    return gate_test.run(
        repo.root,
        whole=whole,
        receipts=repo.root / "r.json",
        lease_root=repo.root / "leases",
        cache=repo.root / "cache",
        env={**_without_an_outer_temp_root(repo.env), "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
        pytest_args=args,
    )


@pytest.mark.parametrize("coverage", ["", "coverage", "pytest-cov"])
def test_long_runs_ignore_default_receipts(repo: Repo, coverage: str) -> None:
    _long_unit(repo, coverage)

    def runs() -> str:
        return "".join(sorted((repo.root / "runs").read_text()))

    assert _run_long_unit(repo) == 0
    assert runs() == "ns"
    assert _run_long_unit(repo) == 0
    assert runs() == "ns"
    assert _run_long_unit(repo, "-m long") == 0
    assert runs() == "blns"
    assert _run_long_unit(repo, whole=True) == 0
    assert runs() == "bbllnnss"


@pytest.mark.parametrize("coverage", ["", "coverage", "pytest-cov"])
@pytest.mark.parametrize("file", ["tests/a/test_a.py", "src/app/value.py"])
def test_source_and_test_edits_rerun_the_selection_that_excludes_long(repo: Repo, coverage: str, file: str) -> None:
    _long_unit(repo, coverage)
    assert _run_long_unit(repo) == 0
    assert "".join(sorted((repo.root / "runs").read_text())) == "ns"
    repo.write(file, (repo.root / file).read_text() + "\n")
    assert _run_long_unit(repo) == 0
    assert "".join(sorted((repo.root / "runs").read_text())) == "nnss"


@pytest.mark.parametrize("coverage", ["coverage", "pytest-cov"])
def test_coverage_slow_pass_runs_slow_tests_and_deselects_long(repo: Repo, coverage: str) -> None:
    _long_unit(repo, coverage)
    manifest = (repo.root / "pyproject.toml").read_text()
    repo.write("pyproject.toml", manifest.replace("[tool.blueprint.test]\n", '[tool.blueprint.test]\nmarks = "not slow"\n'))
    assert _run_long_unit(repo) == 0
    assert "".join(sorted((repo.root / "runs").read_text())) == "ns"


@pytest.mark.parametrize("coverage", ["", "coverage", "pytest-cov"])
def test_an_all_long_unit_passes_the_gate_but_its_receipt_cannot_hide_long_failures(repo: Repo, coverage: str) -> None:
    repo.write(
        "pyproject.toml",
        _WORKSPACE
        + f'[tool.blueprint.test]\ncoverage = "{coverage}"\n'
        + ('pytest-args = ["-p", "pytest_cov"]\n' if coverage == "pytest-cov" else "")
        + '[tool.blueprint.test.units.a]\npaths = ["tests/a"]\n'
        + '[tool.pytest.ini_options]\naddopts = "--strict-markers"\nmarkers = ["long: opt in"]\n',
    )
    repo.write("tests/a/test_a.py", "import pytest\n@pytest.mark.long\ndef test_long():\n    assert False\n")

    assert _run_long_unit(repo) == 0
    assert _run_long_unit(repo) == 0
    assert _run_long_unit(repo, "-m long") != 0


def test_test_all_shuffles_only_when_the_repo_asks_for_it(repo: Repo) -> None:
    repo.write("pyproject.toml", _WORKSPACE)
    seen: list[tuple[list[str], str | None]] = []
    _whole(repo, seen)
    assert "randomly" not in _runner_args(seen)
    repo.write("pyproject.toml", _WORKSPACE + "[tool.blueprint.test]\nrandomize = true\n")
    seen.clear()
    _whole(repo, seen)
    assert "-p randomly" in _runner_args(seen)


def test_test_all_has_no_floor_unless_the_repo_declares_one(repo: Repo) -> None:
    repo.write("pyproject.toml", _WORKSPACE)
    seen: list[tuple[list[str], str | None]] = []
    assert _whole(repo, seen) == 0
    assert "--cov" not in _runner_args(seen)
    assert not any("coverage" in cmd for cmd, _ in seen)


@pytest.mark.parametrize("declared", ["[tool.blueprint.test]\nfloor = 80\n", "[tool.coverage.report]\nfail_under = 80\n"])
def test_a_declared_floor_is_judged_once_over_every_stage(repo: Repo, declared: str) -> None:
    repo.write("pyproject.toml", _WORKSPACE + declared)
    seen: list[tuple[list[str], str | None]] = []
    assert _whole(repo, seen) == 0
    args = _runner_args(seen)
    assert "--cov-append" in args
    assert "--cov-fail-under=0" in args
    report = seen[-1][0]
    assert report[-3:] == ["report", "--show-missing", "--fail-under=80"]


@pytest.mark.parametrize("chain", ["", "blueprint-v0.51.0"])
def test_a_floor_that_is_not_met_fails_test_all(repo: Repo, chain: str) -> None:
    repo.write("pyproject.toml", _WORKSPACE + "[tool.blueprint.test]\nfloor = 80\n")
    repo.write("packages/a/pyproject.toml", _WORKSPACE)
    seen: list[tuple[list[str], str | None]] = []
    assert (
        gate_test.run(
            repo.root,
            receipts=None,
            lease_root=None,
            execute=_fake(seen, fail="--fail-under=80"),
            env={**repo.env, "BLUEPRINT_RELEASE_CHAIN": chain},
            whole=True,
        )
        == 1
    )


def test_a_floor_is_not_judged_when_pytest_args_turn_the_cov_plugin_off(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.write("pyproject.toml", _WORKSPACE + '[tool.blueprint.test]\nfloor = 80\npytest-args = ["-p", "no:cov"]\n')
    seen: list[tuple[list[str], str | None]] = []
    assert _whole(repo, seen) == 0
    assert "--cov" not in _runner_args(seen)
    assert "floor" in capsys.readouterr().err


def test_test_all_with_pytest_arguments_is_an_override_with_no_floor(repo: Repo) -> None:
    repo.write("pyproject.toml", _WORKSPACE + "[tool.blueprint.test]\nfloor = 80\n")
    seen: list[tuple[list[str], str | None]] = []
    code = gate_test.run(repo.root, receipts=None, lease_root=None, pytest_args="-m slow", execute=_fake(seen), env=repo.env, whole=True)
    assert code == 0
    assert "-m slow" in _runner_args(seen)
    assert "--cov" not in _runner_args(seen)
    assert not any("coverage" in cmd for cmd, _ in seen)


def test_test_all_of_a_unit_repo_hands_the_unit_runner_every_unit_with_marks_off(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(unit_runner, "combine", lambda *_a, **_k: 0)
    repo.write(
        "pyproject.toml",
        _WORKSPACE
        + '[tool.blueprint.test]\ncoverage = "coverage"\nmarks = "not slow"\n[tool.blueprint.test.units.a]\npaths = ["tests/a"]\n',
    )
    repo.write("tests/a/test_a.py", "def test_a():\n    assert True\n")
    seen: list[tuple[list[str], str | None]] = []
    assert _whole(repo, seen) == 0
    runner = next(c for c, stdin in seen if stdin is not None and "blueprint.unit_runner" in c)
    assert "--whole" in runner
    assert next(stdin for _, stdin in seen if stdin) == "tests/a\t\n"


def test_the_blueprint_floor_wins_over_coverage_report_fail_under(repo: Repo) -> None:
    repo.write("pyproject.toml", _WORKSPACE + "[tool.blueprint.test]\nfloor = 80\n[tool.coverage.report]\nfail_under = 95\n")
    seen: list[tuple[list[str], str | None]] = []
    assert _whole(repo, seen) == 0
    assert seen[-1][0][-1] == "--fail-under=80"


@pytest.mark.parametrize("whole", [False, True])
def test_the_configured_environment_reaches_every_test_run(repo: Repo, *, whole: bool) -> None:
    repo.write("pyproject.toml", _WORKSPACE + '[tool.blueprint.test]\nenv = { COVERAGE_CORE = "sysmon" }\n')
    envs: list[dict[str, str]] = []

    def fake(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        envs.append(env)
        return 0, "tests\t\n" if stdin is None else ""

    assert gate_test.run(repo.root, receipts=None, lease_root=None, execute=fake, env={"INHERITED": "yes"}, whole=whole) == 0
    seen = dict(envs[-1])
    assert "PYTEST_DEBUG_TEMPROOT" in seen
    del seen["PYTEST_DEBUG_TEMPROOT"]
    assert seen == {
        "INHERITED": "yes",
        "COVERAGE_CORE": "sysmon",
        "GATE_TEST_BUDGET": "strict" if whole else "warn",
        **({"GATE_BACKGROUND": "1"} if whole else {}),
    }


_SLOW = _WORKSPACE + '[tool.blueprint.test]\nmarks = "not slow"\n'


def _tests(seen: list[tuple[list[str], str | None]]) -> list[tuple[list[str], str | None]]:
    tests: list[tuple[list[str], str | None]] = []
    for cmd, stdin in seen:
        if stdin is not None and "gate_runner" in cmd:
            if "test-series" in cmd:
                tests.extend(([sys.executable, "-m", "gate_runner", *row["argv"]], row["plan"]) for row in json.loads(stdin))
            elif "test" in cmd:
                tests.append((cmd, stdin))
    return tests


def test_check_runs_the_slow_tests_of_a_suite_whose_key_has_no_slow_receipt(repo: Repo, tmp_path: Path) -> None:
    repo.write("packages/a/pyproject.toml", _WORKSPACE)
    repo.write("pyproject.toml", _SLOW)
    seen: list[tuple[list[str], str | None]] = []
    receipts = tmp_path / "r.json"
    code = gate_test.run(repo.root, whole=False, receipts=receipts, lease_root=None, execute=_fake(seen), env=repo.env)
    assert code == 0
    assert sum("test-series" in cmd for cmd, _ in seen) == 1
    normal, slow = _tests(seen)
    assert "not slow" in " ".join(normal[0])
    assert normal[0][normal[0].index("--receipts") + 1] == str(receipts)
    assert slow[0][slow[0].index("--receipts") + 1] == str(tmp_path / "slow-r.json")
    assert "-m slow" in " ".join(slow[0])
    assert "not slow" not in " ".join(slow[0])
    assert slow[1] == normal[1]
    assert str(slow[1]).startswith("packages/a/tests\tk1-")


@pytest.mark.parametrize(
    ("settings", "args", "whole"),
    [
        ('[tool.blueprint.test]\nmarks = "not net"\n', None, False),
        ("", None, False),
        ('[tool.blueprint.test]\nmarks = "not slow"\n', "-k x", False),
        ('[tool.blueprint.test]\nmarks = "not slow"\n', None, True),
    ],
)
def test_no_slow_pass_unless_the_per_commit_run_leaves_slow_out(repo: Repo, settings: str, args: str | None, whole: bool) -> None:
    repo.write("packages/a/pyproject.toml", _WORKSPACE)
    repo.write("pyproject.toml", _WORKSPACE + settings)
    seen: list[tuple[list[str], str | None]] = []
    code = gate_test.run(repo.root, whole=whole, receipts=None, lease_root=None, pytest_args=args, execute=_fake(seen), env=repo.env)
    assert code == 0
    assert len(_tests(seen)) == 1


def test_a_failing_per_commit_run_skips_the_slow_pass(repo: Repo) -> None:
    repo.write("packages/a/pyproject.toml", _WORKSPACE)
    repo.write("pyproject.toml", _SLOW)
    seen: list[tuple[list[str], str | None]] = []

    def fake(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        seen.append((cmd, stdin))
        return (1, "") if stdin is not None else (0, "packages/a/tests\tk1\n")

    assert gate_test.run(repo.root, whole=False, receipts=None, lease_root=None, execute=fake, env=repo.env) == 1
    assert sum("test-series" in cmd for cmd, _ in seen) == 1


def test_a_unit_repo_runs_its_slow_pass_through_the_unit_runner_without_keeping_data(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(unit_runner, "combine", lambda *_a, **_k: 0)
    repo.write(
        "pyproject.toml",
        _SLOW + 'coverage = "coverage"\n[tool.blueprint.test.units.a]\npaths = ["tests/a"]\n',
    )
    repo.write("tests/a/test_a.py", "def test_a():\n    assert True\n")
    seen: list[tuple[list[str], str | None]] = []
    assert gate_test.run(repo.root, whole=False, receipts=None, lease_root=None, execute=_fake(seen), env=repo.env) == 0
    slow = [cmd for cmd, stdin in _tests(seen) if stdin is not None and "blueprint.unit_runner" in cmd][-1]
    assert "--only=slow" in slow
    assert any(a.startswith("--keys=") for a in slow)


@pytest.mark.long
@pytest.mark.slow(
    budget=60,
    reason="five real gate runs, one pytest process per unit each: 16 s alone, 21 s on clean main; a fake runner proves nothing",
)
def test_editing_a_slow_test_runs_it_in_check_and_a_docs_change_does_not(repo: Repo, tmp_path: Path) -> None:
    count = tmp_path / "count"
    marker = (
        f"from pathlib import Path\nimport pytest\n\n@pytest.mark.slow\ndef test_wheel():\n    Path({str(count)!r}).open('a').write('s')\n"
    )
    repo.write(
        "pyproject.toml",
        '[project]\nname = "x"\n[tool.pytest.ini_options]\nmarkers = ["slow: costs seconds"]\n'
        '[tool.blueprint.test]\nmarks = "not slow"\n[tool.blueprint.test.units.packaging]\npaths = ["tests/packaging"]\n',
    )
    repo.write("tests/packaging/test_wheel_ui.py", marker)
    repo.write("docs/notes.md", "one\n")

    def check() -> int:
        return gate_test.run(
            repo.root, whole=False, receipts=tmp_path / "r.json", lease_root=tmp_path / "leases", cache=tmp_path / "cache", env=repo.env
        )

    assert check() == 0
    assert count.read_text() == "s"
    assert check() == 0
    assert count.read_text() == "s"
    repo.write("docs/notes.md", "two\n")
    assert check() == 0
    assert count.read_text() == "s"
    repo.write("tests/packaging/test_wheel_ui.py", marker + "# edited\n")
    assert check() == 0
    assert count.read_text() == "ss"


def _runner_command(seen: list[tuple[list[str], str | None]]) -> list[str]:
    return next(c for c, stdin in seen if stdin is not None and "gate_runner" in c)


def test_the_runner_sizes_its_own_pool_unless_the_repo_caps_the_workers(repo: Repo) -> None:
    repo.write("pyproject.toml", _WORKSPACE)
    seen: list[tuple[list[str], str | None]] = []
    assert _whole(repo, seen) == 0
    assert "--workers" not in _runner_command(seen)
    repo.write("pyproject.toml", _WORKSPACE + "[tool.blueprint.test]\nworkers = 4\n")
    seen.clear()
    assert _whole(repo, seen) == 0
    cmd = _runner_command(seen)
    assert cmd[cmd.index("--workers") + 1] == "4"
    assert "--release-pool" in cmd
    seen.clear()
    assert gate_test.run(repo.root, whole=False, receipts=None, lease_root=None, execute=_fake(seen), env=repo.env) == 0
    cmd = _runner_command(seen)
    assert cmd[cmd.index("--workers") + 1] == "4"
    assert "--release-pool" not in cmd


def test_a_workers_value_that_is_not_a_positive_whole_number_caps_nothing(repo: Repo) -> None:
    for bad in ("0", "-2", "2.5", '"four"', "true"):
        repo.write("pyproject.toml", _WORKSPACE + f"[tool.blueprint.test]\nworkers = {bad}\n")
        assert config.tool(repo.root)[0].test.workers is None, bad


def _planned(repo: Repo, args: str, *, whole: bool = False) -> tuple[int, list[tuple[list[str], str | None]]]:
    seen: list[tuple[list[str], str | None]] = []

    def fake(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        seen.append((cmd, stdin))
        return 0, "packages/a/tests\tk1\npackages/b/tests\tk2\n" if stdin is None else ""

    code = gate_test.run(repo.root, whole=whole, receipts=None, lease_root=None, pytest_args=args, execute=fake, env=repo.env)
    return code, seen


@pytest.mark.parametrize(
    ("args", "paths", "options"),
    [
        ("./packages/a/tests/test_x.py::test_one -x", ["packages/a/tests/test_x.py::test_one"], "-x"),
        ("-k tests -m slow packages/a/tests/", ["packages/a/tests"], "-k tests -m slow"),
        ("tests/gone.py", ["tests/gone.py"], ""),
    ],
)
def test_a_named_path_is_all_that_is_planned(repo: Repo, args: str, paths: list[str], options: str) -> None:
    repo.write("packages/a/pyproject.toml", '[project]\nname = "a"\n')
    repo.write("packages/a/tests/test_x.py", "def test_one():\n    pass\n")
    repo.write("tests/test_root.py", "def test_root():\n    pass\n")
    code, seen = _planned(repo, args)
    assert code == 0
    [(cmd, stdin)] = seen
    assert stdin == "".join(f"{path}\t\n" for path in paths)
    assert cmd[-1] == f"--pytest-args={options}"


def test_options_alone_keep_every_planned_suite(repo: Repo) -> None:
    repo.write("packages/a/pyproject.toml", '[project]\nname = "a"\n')
    repo.write("tests/test_root.py", "def test_root():\n    pass\n")
    _, seen = _planned(repo, "-k tests")
    assert seen[-1][1] == "packages/a/tests\t\npackages/b/tests\t\n"


def _units(repo: Repo) -> None:
    repo.write(
        "pyproject.toml",
        '[project]\nname = "x"\n[tool.blueprint.test]\ncoverage = "coverage"\n'
        '[tool.blueprint.test.units.a]\npaths = ["tests/a"]\n[tool.blueprint.test.units.b]\npaths = ["tests/b"]\n',
    )
    for unit in ("a", "b"):
        repo.write(f"tests/{unit}/test_{unit}.py", f"def test_{unit}():\n    pass\n")


def test_a_named_file_of_a_unit_repo_runs_only_that_file_and_keeps_no_coverage(repo: Repo) -> None:
    _units(repo)
    code, seen = _planned(repo, "tests/a/test_a.py")
    assert code == 0
    [(cmd, stdin)] = seen
    assert stdin == "tests/a/test_a.py\t\n"
    assert cmd[cmd.index("--") + 1 :][1:3] == ["-m", "blueprint.unit_runner"]


def test_a_named_path_no_unit_holds_is_refused(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    _units(repo)
    repo.write("elsewhere/test_e.py", "def test_e():\n    pass\n")
    code, seen = _planned(repo, "elsewhere/test_e.py")
    assert (code, seen) == (2, [])
    assert "elsewhere/test_e.py" in capsys.readouterr().err


@pytest.mark.long
def test_the_unit_runner_runs_a_named_file_and_stores_no_data_for_it(repo: Repo) -> None:
    _units(repo)
    repo.write("tests/a/test_other.py", "def test_other():\n    assert False\n")
    cache = repo.root / "cache"
    argv = ["--repo", str(repo.root), "--cache", str(cache), "--keys", '{"a": "k", "b": "k"}', "tests/a/test_a.py"]
    assert unit_runner.main(argv) == 0
    assert not list(cache.glob("*.cov"))


def _without_an_outer_temp_root(env: dict[str, str]) -> dict[str, str]:
    return {name: value for name, value in env.items() if name != "PYTEST_DEBUG_TEMPROOT"}


def _hold_deletion(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    shim = tmp_path / "held-rm"
    shim.mkdir()
    release = tmp_path / "release"
    real = shutil.which("rm")
    rm = shim / "rm"
    rm.write_text(f'#!/bin/sh\nwhile [ ! -e "{release}" ]; do sleep 0.05; done\nexec "{real}" "$@"\n')
    rm.chmod(0o755)
    monkeypatch.setenv("PATH", f"{shim}{os.pathsep}{os.environ['PATH']}")
    return release


def _until(condition: Callable[[], bool]) -> bool:
    for _ in range(600):
        if condition():
            return True
        threading.Event().wait(0.05)
    return False


def test_the_gate_returns_before_its_temporary_root_is_deleted(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    temp = tmp_path / "system-temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    release = _hold_deletion(tmp_path, monkeypatch)

    def fake(command: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        if stdin is not None:
            (Path(env["PYTEST_DEBUG_TEMPROOT"]) / "a-tmp-path").write_text("x")
        return 0, "tests\t\n"

    env = _without_an_outer_temp_root(repo.env)
    assert gate_test.run(repo.root, whole=False, receipts=None, lease_root=None, pytest_args="", execute=fake, env=env) == 0
    left = list(temp.rglob("a-tmp-path"))
    release.touch()

    assert left
    assert _until(lambda: not list(temp.iterdir()))


def test_deleting_the_temporary_root_touches_nothing_outside_it(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    temp = tmp_path / "system-temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "kept").write_text("x")
    (outside / "kept").chmod(0o400)
    (temp / "blueprint-trash-a-link").symlink_to(outside)
    (temp / "blueprint-gate-anothers-live-root").mkdir()
    left = temp / "blueprint-trash-left-by-a-killed-delete"
    (left / "deep").mkdir(parents=True)

    def fake(command: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        if stdin is not None:
            locked = Path(env["PYTEST_DEBUG_TEMPROOT"]) / "locked"
            locked.mkdir()
            (locked / "way-out").symlink_to(outside)
            locked.chmod(0o500)
        return 0, "tests\t\n"

    env = _without_an_outer_temp_root(repo.env)
    assert gate_test.run(repo.root, whole=False, receipts=None, lease_root=None, pytest_args="", execute=fake, env=env) == 0

    kept = ["blueprint-gate-anothers-live-root", "blueprint-trash-a-link"]
    assert _until(lambda: sorted(p.name for p in temp.iterdir()) == kept)
    assert (outside / "kept").read_text() == "x"
    assert (outside / "kept").stat().st_mode & 0o777 == 0o400
