"""A gate run from inside a project folder judges that project's steps only, and records no pass."""

from __future__ import annotations

import os
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest
from gate_runner.scope import scope_steps

if TYPE_CHECKING:
    from pathlib import Path

LABELS = {"lint": "backend:lint", "test": "backend:test", "ui-test": "frontend:ui-test", "blueprint": "repo:blueprint", "t2": "root:t2"}


def test_from_a_project_folder_only_that_projects_steps_remain(tmp_path: Path) -> None:
    (tmp_path / "backend").mkdir()
    names, project = scope_steps(["blueprint", "lint", "test", "ui-test"], LABELS, tmp_path, tmp_path / "backend")
    assert (names, project) == (["lint", "test"], "backend")


def test_from_below_a_project_folder_it_is_still_that_project(tmp_path: Path) -> None:
    (tmp_path / "frontend" / "src").mkdir(parents=True)
    assert scope_steps(["lint", "ui-test"], LABELS, tmp_path, tmp_path / "frontend" / "src") == (["ui-test"], "frontend")


@pytest.mark.parametrize("where", [".", "docs", "elsewhere"])
def test_from_the_root_or_a_folder_no_project_holds_every_step_runs(tmp_path: Path, where: str) -> None:
    (tmp_path / "docs").mkdir()
    names = ["blueprint", "lint", "ui-test"]
    assert scope_steps(names, LABELS, tmp_path, tmp_path / where) == (names, None)


def test_a_gate_with_no_labels_is_never_scoped(tmp_path: Path) -> None:
    (tmp_path / "backend").mkdir()
    assert scope_steps(["lint", "test"], {}, tmp_path, tmp_path / "backend") == (["lint", "test"], None)


def test_the_root_project_is_the_whole_repo(tmp_path: Path) -> None:
    (tmp_path / "ui").mkdir()
    labels = {"a": "root:a", "b": "ui:b"}
    assert scope_steps(["a", "b"], labels, tmp_path, tmp_path) == (["a", "b"], None)
    assert scope_steps(["a", "b"], labels, tmp_path, tmp_path / "ui") == (["b"], "ui")


def test_a_scoped_gate_notes_that_it_judged_only_part_so_no_pass_is_recorded(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "backend").mkdir(parents=True)
    fake = tmp_path / "just"
    fake.write_text("#!/bin/sh\necho ok\n")
    fake.chmod(0o755)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    cmd = [
        sys.executable, "-m", "gate_runner", "steps", "--runner", str(fake), "--repo", str(repo), "--invoked-from", str(repo / "backend"),
        "--label", "a=backend:a", "--label", "b=frontend:b", "a", "b",
    ]  # fmt: skip
    done = subprocess.run(cmd, capture_output=True, text=True, check=False, env={**os.environ, "GATE_SLOTS": "0"})
    assert done.returncode == 0, done.stderr
    assert "backend:a" in done.stderr
    assert "frontend:b" not in done.stderr
    assert "only the backend project" in done.stderr
    marker = subprocess.run(["git", "rev-parse", "--git-dir"], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()
    assert (repo / marker / "gate-unjudged").is_file()
