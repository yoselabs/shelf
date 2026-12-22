"""Gate, test and verify settings live in `.config/blueprint.toml` too, so a repo without Python can set them (shelf-caap.12)."""

from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING

import pytest
from blueprint import config, gate_py, gate_units, render
from blueprint.runner import run
from blueprint.testing import run_cli

if TYPE_CHECKING:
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
    assert _preflight(repo) == ["blueprint", "lint-changed", "arch", "size", "stdlib-shadow"]
    assert _inputs(repo)["arch"] == [f"backend/{g}" for g in ("*.py", "*.pyi", "*pyproject.toml", "*uv.lock", "*.importlinter")]


def test_only_the_stacks_own_steps_are_scoped_to_its_folder(repo: Repo) -> None:
    _backend(repo, '[project]\nname = "x"\n[[tool.blueprint.gate.step]]\nname = "own"\ncommand = "c"\nenv = "stack"\nreads = ["s/*"]\n')
    inputs = _inputs(repo)
    assert inputs["lint-changed"] == inputs["test"] == ["backend/*"]
    assert inputs["typecheck"][0] == "backend/*.py"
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
    repo.write("pyproject.toml", '[project]\nname = "x"\n[tool.blueprint.gate]\nlint-paths = ["src"]\n')
    repo.write(STATE, '[gate]\nspell-paths = ["docs"]\n[test]\nworkers = 2\n[verify]\nplatforms = ["linux"]\n')
    tool, unknown = config.tool(repo.root)
    assert (tool.gate.lint_paths, tool.gate.spell_paths, tool.test.workers, tool.verify.platforms) == (("src",), ("docs",), 2, ("linux",))
    assert unknown == []
    assert config.problems(repo.root) == []


_BOTH = [("gate", "lint-paths", '["a"]'), ("test", "floor", "50"), ("verify", "pure-core", "[]")]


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
    repo.write("pyproject.toml", '[project]\nname = "x"\n[tool.blueprint.gate]\nlint-paths = ["a"]\n')
    repo.write(STATE, '[gate]\nlint-paths = ["b"]\n')
    repo.commit()
    done = run_cli(["gate", "render", "--check", "--repo", str(repo.root)])
    assert done.returncode == 2
    assert "Traceback" not in done.stderr
    assert "lint-paths" in done.stderr
    rows = {r.id: r for r in run(repo.root, concern="gate", env=repo.env).rows}
    assert "lint-paths" in rows["gate.lint-paths-cover-python"].evidence


def test_a_step_run_in_the_stack_folder_reads_the_repos_settings(repo: Repo) -> None:
    repo.write(STATE, '[gate]\nlint-paths = ["app"]\n[test]\npytest-args = ["-q"]\n')
    _backend(repo)
    assert gate_py.lint_paths(repo.root / "backend") == ["app"]
    assert gate_units.read_config(repo.root / "backend").pytest_args == ("-q",)


def test_an_unknown_key_of_a_neutral_table_names_the_state_file(repo: Repo) -> None:
    repo.write(STATE, '[gate]\nlint-path = ["app"]\n')
    [problem] = config.problems(repo.root)
    assert STATE in problem
    assert "gate.lint-path" in problem


def test_neutral_settings_start_the_stack_steps_and_the_whole_lint(repo: Repo) -> None:
    repo.write(STATE, '[gate]\nlint-paths = ["app"]\n')
    repo.write("backend/app/a.py", "x = 1\n")
    repo.write("backend/app/b.py", "y = 1\n")
    _backend(repo)
    assert _inputs(repo)["lint-changed"] == ["backend/*", STATE]
    assert _inputs(repo)["test"] == ["backend/*", STATE]
    repo.write(STATE, '[gate]\nlint-paths = ["app"]\nspell-paths = ["app"]\n')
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
