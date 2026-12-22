"""A declared gate step: `[[tool.blueprint.gate.step]]` is the engine's own `Step` record: parallel, keyed, optionally capped."""

from __future__ import annotations

import re
import shutil
import subprocess
import tomllib
from typing import TYPE_CHECKING

import pytest
from blueprint import render

if TYPE_CHECKING:
    from blueprint.testing import Repo

PART = ".config/blueprint/steps.just"
TWO = (
    '[project]\nname = "x"\n'
    '[[tool.blueprint.gate.step]]\nname = "contract"\ncommand = "uv run python s.py"\nreads = ["src/*", "s.py"]\nneeds = ["ui-install"]\n'
    "max-rss-mb = 2048\n"
    '[[tool.blueprint.gate.step]]\nname = "docs"\ncommand = "echo docs"\n'
)


def _declare(repo: Repo, text: str = TWO) -> None:
    repo.write("pyproject.toml", text)
    repo.write("uv.lock", "")


def test_an_entry_renders_its_command_and_a_capped_one_runs_under_gate_runner_capped(repo: Repo) -> None:
    _declare(repo)
    part = render.parts(repo.root)[PART]
    assert "\nstep-docs:\n    echo docs\n" in part
    assert "\nstep-contract: ui-install\n    uv run python -m gate_runner capped --max-rss-mb 2048 -- sh -c 'uv run python s.py'\n" in part


def test_each_entry_joins_the_parallel_steps_of_check(repo: Repo) -> None:
    _declare(repo)
    base = render.parts(repo.root)[".config/blueprint/base.just"]
    names = re.findall(r'"([\w-]+)"', base.split("(steps ", 1)[1].split(")", 1)[0])
    assert {"step-contract", "step-docs"} <= set(names)


def test_an_entry_with_no_command_a_bad_name_or_two_lines_renders_nothing(repo: Repo) -> None:
    _declare(
        repo,
        '[project]\nname = "x"\n[[tool.blueprint.gate.step]]\nname = "no-command"\n'
        '[[tool.blueprint.gate.step]]\nname = "Bad Name"\ncommand = "c"\n'
        '[[tool.blueprint.gate.step]]\nname = "two"\ncommand = "a\\nb"\n',
    )
    assert PART not in render.parts(repo.root)


def test_just_syntax_in_a_command_is_escaped(repo: Repo) -> None:
    _declare(repo, '[project]\nname = "x"\n[[tool.blueprint.gate.step]]\nname = "braces"\ncommand = "echo {{x}}"\n')
    assert '    echo {{ "{{" }}x}}\n' in render.parts(repo.root)[PART]


def test_a_repo_with_no_entries_renders_no_steps_part(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "x"\n')
    assert PART not in render.parts(repo.root)


def test_the_default_inputs_are_the_reads_and_the_declaration_or_everything(repo: Repo) -> None:
    _declare(repo)
    table = tomllib.loads(render.parts(repo.root)[render.INPUTS_PART])
    assert table["step-contract"] == ["src/*", "s.py", "*pyproject.toml"]
    assert table["step-docs"] == ["*"]  # no `reads`: it may read anything, so it runs on any change


def test_a_stack_step_lands_in_its_own_part_run_in_the_stack_folder(repo: Repo) -> None:
    _declare(repo, '[project]\nname = "x"\n[[tool.blueprint.gate.step]]\nname = "own"\ncommand = "pytest -q"\nenv = "stack"\n')
    parts = render.parts(repo.root)
    assert PART not in parts
    assert "\nstep-own:\n    pytest -q\n" in parts[".config/blueprint/steps-stack.just"]
    assert "working-directory" not in parts[".config/blueprint/steps-stack.just"]  # the stack is at the root: no folder to enter


@pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")
def test_the_rendered_part_is_valid_just(repo: Repo) -> None:
    _declare(repo, TWO.replace('needs = ["ui-install"]\n', ""))
    render.write(repo.root)
    done = subprocess.run(["just", "--list"], cwd=repo.root, capture_output=True, text=True, check=False, timeout=60)
    assert done.returncode == 0, done.stderr
    assert "step-docs" in done.stdout
    assert render.check(repo.root) == 0
