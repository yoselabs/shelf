from __future__ import annotations

import os
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest
from gate_runner.scope import member_invocation, scope_steps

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


@pytest.mark.parametrize(
    "where",
    [
        pytest.param(".", id="rest-335-0"),
        pytest.param("docs", id="rest-335-1"),
    ],
)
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
    fake.write_text('#!/bin/sh\n[ "$GATE_INVOKED_FROM" = "$EXPECTED_INVOCATION" ] || exit 1\necho ok\n')
    fake.chmod(0o755)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    cmd = [
        sys.executable, "-m", "gate_runner", "steps", "--runner", str(fake), "--repo", str(repo), "--invoked-from", str(repo / "backend"),
        "--label", "a=backend:a", "--label", "b=frontend:b", "a", "b",
    ]  # fmt: skip
    env = {
        **os.environ,
        "GATE_SLOTS": "0",
        "EXPECTED_INVOCATION": str(repo / "backend"),
    }
    done = subprocess.run(cmd, capture_output=True, text=True, check=False, env=env)
    assert done.returncode == 0, done.stderr
    assert "backend:a" in done.stderr
    assert "frontend:b" not in done.stderr
    assert "only the backend project" in done.stderr
    marker = subprocess.run(["git", "rev-parse", "--git-dir"], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()
    assert (repo / marker / "gate-unjudged").is_file()


@pytest.mark.parametrize("step", ["typecheck", "deps", "lint-changed"])
def test_partial_workspace_gate_without_project_labels_cannot_record_step_passes(tmp_path: Path, step: str) -> None:
    repo = tmp_path / "repo"
    (repo / "one").mkdir(parents=True)
    (repo / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["one"]\n')
    (repo / "one/pyproject.toml").write_text('[project]\nname = "one"\n')
    (repo / ".config").mkdir()
    (repo / ".config/gate-inputs.toml").write_text(f'{step} = ["*"]\n')
    fake = tmp_path / "just"
    fake.write_text('#!/bin/sh\n[ "$GATE_INVOKED_FROM" = "$EXPECTED_INVOCATION" ]\n')
    fake.chmod(0o755)
    env = {**os.environ, "GATE_SLOTS": "0", "EXPECTED_INVOCATION": str(repo / "one")}
    env.pop("GIT_DIR", None)
    env.pop("GIT_INDEX_FILE", None)
    subprocess.run(["git", "init", "-q"], cwd=repo, env=env, check=True)
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "gate_runner",
            "steps",
            "--runner",
            str(fake),
            "--repo",
            str(repo),
            "--invoked-from",
            str(repo / "one"),
            step,
        ],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    assert done.returncode == 0, done.stderr
    assert (repo / ".git/gate-unjudged").is_file()
    assert not (repo / ".git/gate-receipts.json").exists()


@pytest.mark.parametrize(
    ("where", "expected"),
    [
        (".", False),
        ("python", False),
        ("python/tools", False),
        ("python/tests", False),
        ("python/one", True),
        ("python/one/src", True),
        ("python/excluded", False),
        ("outside", False),
    ],
)
def test_only_uv_workspace_members_are_partial(tmp_path: Path, where: str, *, expected: bool) -> None:
    workspace = tmp_path / "python"
    workspace.mkdir()
    (workspace / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["*"]\nexclude = ["excluded"]\n')
    for name in ("one", "excluded"):
        (workspace / name / "src").mkdir(parents=True)
        (workspace / name / "pyproject.toml").write_text(f'[project]\nname = "{name}"\n')
    assert member_invocation(tmp_path, tmp_path / where) is expected


def test_workspaces_above_the_repo_do_not_make_it_partial(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["*"]\n')
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "pyproject.toml").write_text('[project]\nname = "repo"\n')
    assert not member_invocation(repo, repo)
    assert not member_invocation(repo, tmp_path)
