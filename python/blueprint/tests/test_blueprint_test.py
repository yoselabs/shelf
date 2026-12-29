from __future__ import annotations

import json
import shlex
import sys
from typing import TYPE_CHECKING

import pytest
from blueprint.__main__ import main

from blueprint import config, gate_test, unit_runner

if TYPE_CHECKING:
    from pathlib import Path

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
    seen: dict[str, object] = {}

    def capture_run(*_args: object, **kwargs: object) -> int:
        seen.update(kwargs)
        return 0

    monkeypatch.setattr(gate_test, "run", capture_run)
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


def _combined_units_pass(*_args: object, **_kwargs: object) -> int:
    return 0


def test_test_all_of_a_unit_repo_hands_the_unit_runner_every_unit_with_marks_off(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(unit_runner, "combine", _combined_units_pass)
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
    monkeypatch.setattr(unit_runner, "combine", _combined_units_pass)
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
