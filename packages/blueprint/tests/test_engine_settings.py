"""Gate, test and verify settings live in `.config/blueprint.toml` too, so a repo without Python can set them (shelf-caap.12)."""

from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING

import pytest
from blueprint import config, gate_py, gate_test, gate_units, render
from blueprint.runner import run
from blueprint.testing import run_cli

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

STATE = ".config/blueprint.toml"
BASE = ".config/blueprint/base.just"
STEPS = ".config/blueprint/steps.just"
STEP = '[[gate.step]]\nname = "docs"\ncommand = "echo docs"\nreads = ["docs/*"]\n'


def _preflight(repo: Repo) -> list[str]:
    base = render.parts(repo.root)[BASE]
    line = next(line for line in base.splitlines() if "gate_runner steps --gate-slots 0 " in line)
    return line.split("{{ just_executable() }} ", 1)[1].replace('"', "").split()


def _inputs(repo: Repo) -> dict[str, list[str]]:
    return tomllib.loads(render.parts(repo.root)[render.INPUTS_PART])


def _backend(repo: Repo, pyproject: str = '[project]\nname = "x"\n') -> None:
    repo.write("backend/pyproject.toml", pyproject)
    repo.write("backend/uv.lock", "")
    repo.commit()


# What the render already does, pinned before the Step record took it over.


def test_preflight_runs_the_six_quick_steps_in_their_own_order_then_the_repos(repo: Repo) -> None:
    repo.write(
        "pyproject.toml",
        '[project]\nname = "x"\n[tool.importlinter]\nroot_package = "x"\n[tool.shelf-size]\ncode-file = 400\n'
        '[tool.blueprint.gate]\nsteps = ["scans"]\npreflight = ["scans"]\n',
    )
    repo.write("uv.lock", "")
    repo.write("tools/run.sh", "#!/usr/bin/env bash\n" + "echo hi\n" * 10)
    assert _preflight(repo) == ["blueprint", "lint-changed", "arch", "size", "stdlib-shadow", "scripts", "scans"]


def test_a_repos_own_step_with_a_standard_name_counts_as_that_step(repo: Repo) -> None:
    _backend(repo, '[project]\nname = "x"\n[tool.blueprint.gate]\nsteps = ["size", "arch"]\n')
    assert _preflight(repo) == ["blueprint", "lint-changed", "arch", "size", "stdlib-shadow", "scripts"]
    assert _inputs(repo)["arch"] == [f"backend/{g}" for g in ("*.py", "*.pyi", "*pyproject.toml", "*uv.lock", "*.importlinter")]


def test_only_the_stacks_own_steps_are_scoped_to_its_folder(repo: Repo) -> None:
    _backend(repo, '[project]\nname = "x"\n[[tool.blueprint.gate.step]]\nname = "own"\ncommand = "c"\nenv = "stack"\nreads = ["s/*"]\n')
    inputs = _inputs(repo)
    assert inputs["test"] == ["backend/*"]
    assert inputs["lint-changed"] == ["*"]
    assert inputs["typecheck"][0] == "*.py"  # every Python file is named to pyrefly, wherever it is
    assert inputs["stdlib-shadow"] == ["*.py", "*.config/stdlib-shadow/*"]
    assert inputs["step-own"] == ["s/*", "*pyproject.toml"]


# The neutral home.


def test_a_repo_without_python_sets_gate_settings(repo: Repo) -> None:
    repo.write(STATE, f'[gate]\nrelease-gate = true\nsteps = ["scans"]\npreflight = ["scans"]\n{STEP}')
    parts = render.parts(repo.root)
    assert "\nstep-docs:\n    echo docs\n" in parts[STEPS]
    assert "check-all:" in parts[BASE]
    assert _preflight(repo)[-1] == "scans"
    assert tomllib.loads(parts[render.INPUTS_PART])["step-docs"] == ["docs/*", "*pyproject.toml", STATE]


def test_keys_split_between_the_two_files_all_apply(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "x"\n[tool.blueprint.gate]\nsteps = ["arch"]\n')
    repo.write(STATE, '[gate]\nspell-paths = ["docs"]\n[test]\nworkers = 2\n[verify]\nplatforms = ["linux"]\n')
    tool, unknown = config.tool(repo.root)
    assert (tool.gate.steps, tool.gate.spell_paths, tool.test.workers, tool.verify.platforms) == (("arch",), ("docs",), 2, ("linux",))
    assert unknown == []
    assert config.problems(repo.root) == []


_BOTH = [("gate", "spell-paths", '["a"]'), ("test", "floor", "50"), ("verify", "pure-core", "[]")]


@pytest.mark.parametrize(("table", "key", "value"), _BOTH)
def test_a_key_set_in_both_files_fails_naming_both(repo: Repo, table: str, key: str, value: str) -> None:
    repo.write("backend/pyproject.toml", f'[project]\nname = "x"\n[tool.blueprint.{table}]\n{key} = {value}\n')
    repo.write("backend/uv.lock", "")
    repo.write(STATE, f"[{table}]\n{key} = {value}\n")
    repo.commit()
    for folder in (repo.root, repo.root / "backend"):
        with pytest.raises(config.ConflictError) as error:
            config.tool(folder)
        assert f"backend/pyproject.toml [tool.blueprint.{table}]" in str(error.value)
        assert f"{STATE} [{table}]" in str(error.value)
        assert key in str(error.value)


def test_the_conflict_reaches_the_user_as_a_message_from_a_verb_and_the_audit(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "x"\n[tool.blueprint.gate]\nspell-paths = ["a"]\n')
    repo.write(STATE, '[gate]\nspell-paths = ["b"]\n')
    repo.commit()
    done = run_cli(["gate", "render", "--check", "--repo", str(repo.root)])
    assert done.returncode == 2
    assert "Traceback" not in done.stderr
    assert "spell-paths" in done.stderr
    audited = run(repo.root, concern="gate", env=repo.env)
    assert "spell-paths" in str((audited.problems, [r.evidence for r in audited.rows]))


def test_a_step_run_in_the_stack_folder_reads_the_repos_settings(repo: Repo) -> None:
    repo.write(STATE, '[gate]\nspell-paths = ["app"]\n[test]\npytest-args = ["-q"]\n')
    _backend(repo)
    assert gate_py.spell_paths(repo.root / "backend") == ["app"]
    assert gate_units.read_config(repo.root / "backend").pytest_args == ("-q",)


def test_an_unknown_key_of_a_neutral_table_names_the_state_file(repo: Repo) -> None:
    repo.write(STATE, '[gate]\nlint-path = ["app"]\n')
    [problem] = config.problems(repo.root)
    assert STATE in problem
    assert "gate.lint-path" in problem


def test_neutral_settings_start_the_stack_steps_and_the_whole_lint(repo: Repo) -> None:
    repo.write(STATE, '[gate]\nspell-paths = ["app"]\n')
    repo.write("backend/app/a.py", "x = 1\n")
    repo.write("backend/app/b.py", "y = 1\n")
    _backend(repo)
    assert _inputs(repo)["lint-changed"] == ["*"]  # the linters read every code file, wherever it is
    assert _inputs(repo)["test"] == ["backend/*", STATE]
    repo.write(STATE, '[gate]\nspell-paths = ["app"]\n')
    repo.write("backend/app/a.py", "x = 2\n")
    found = gate_py.changed(repo.root / "backend", ["app/*.py"], gate_py.LINT_CONFIGS, scope="changed")
    assert found is not None
    assert sorted(found) == ["app/a.py", "app/b.py"]


def test_a_planned_manifest_is_merged_with_the_state_file(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "x"\n')
    repo.write("uv.lock", "")
    repo.write(STATE, f'[gate]\nsteps = ["scans"]\n{STEP}')
    planned = '[project]\nname = "x"\n[tool.blueprint.gate]\nsteps = ["other"]\n'
    with pytest.raises(config.ConflictError, match="steps"):
        render.parts(repo.root, pyproject_text=planned)


def _suite_keys(repo: Repo) -> str:
    """What a workspace's test run is handed: each suite and the key gate-runner skips it on."""
    seen: list[str] = []

    def fake(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        if stdin is None:
            return 0, "packages/a/tests\tk1\n"
        seen.append(stdin)
        return 0, ""

    assert gate_test.run(repo.root, whole=False, receipts=None, lease_root=None, execute=fake, env=repo.env) == 0
    return seen[0]


@pytest.mark.parametrize("setting", ['pytest-args = ["-x"]', 'env = {A = "1"}', 'marks = "fast"'])
def test_a_test_setting_of_the_state_file_changes_every_suite_key(repo: Repo, setting: str) -> None:
    repo.write("packages/a/pyproject.toml", '[project]\nname = "a"\n')
    bare = _suite_keys(repo)
    assert bare == "packages/a/tests\tk1\n"  # no settings: the adapter's key as it is
    repo.write(STATE, f"[test]\n{setting}\n")
    first = _suite_keys(repo)
    assert first != bare
    repo.write(STATE, f"[test]\n{setting.replace('1', '2').replace('-x', '-v').replace('fast', 'smoke')}\n")
    assert _suite_keys(repo) != first


def test_a_test_setting_of_the_state_file_changes_every_unit_key(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "x"\n')
    repo.write("tests/test_a.py", "def test_a() -> None:\n    pass\n")
    keys = []
    for args in ("-x", "-v"):
        repo.write(STATE, f'[test]\npytest-args = ["{args}"]\n[test.units.all]\npaths = ["tests"]\n')
        keys.append(gate_units.keys(repo.root, gate_units.read_config(repo.root)))
    assert keys[0] != keys[1]


@pytest.mark.parametrize(("table", "step"), [("gate", "lint-changed"), ("test", "test"), ("verify", "blueprint")])
def test_a_step_that_reads_a_table_starts_on_a_change_of_the_state_file(repo: Repo, table: str, step: str) -> None:
    repo.write(STATE, f"[{table}]\n")
    _backend(repo)
    globs = _inputs(repo)[step]
    assert globs == ["*"] or STATE in globs
