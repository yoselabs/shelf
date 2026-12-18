"""A repo that tracks work in beads gets the tasks board recipes in its rendered base; any other repo gets none."""

from __future__ import annotations

import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint import render

if TYPE_CHECKING:
    from blueprint.testing import Repo

_BASE = ".config/blueprint/base.just"


def test_a_beads_repo_renders_tasks_and_tasks_stop(repo: Repo) -> None:
    (repo.root / ".beads").mkdir()
    base = render.parts(repo.root)[_BASE]
    assert "\ntasks port=" in base
    assert "\ntasks-stop:" in base
    assert "-m blueprint.tasks_board" in base
    assert "`" not in base[base.index("tasks port=") :]


def test_a_repo_without_beads_renders_no_tasks_recipes(repo: Repo) -> None:
    base = render.parts(repo.root)[_BASE]
    assert "tasks-stop" not in base
    assert "tasks_board" not in base


@pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")
def test_the_rendered_recipes_parse(repo: Repo) -> None:
    (repo.root / ".beads").mkdir()
    render.write(repo.root)
    repo.write("justfile", "import '.config/blueprint/base.just'\n")
    done = subprocess.run(["just", "--list"], cwd=repo.root, capture_output=True, text=True, check=False, timeout=60)
    assert done.returncode == 0, done.stderr
    assert "tasks-stop" in done.stdout


def test_the_board_help_runs_as_a_module() -> None:
    done = subprocess.run(
        ["python3", "-I", "-m", "blueprint.tasks_board", "--help"], capture_output=True, text=True, check=False, timeout=60
    )
    assert done.returncode == 0
