"""ADR 0036: run from a project folder, bare `blueprint` judges only that project; from the repo root, every project."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from blueprint.projects import locate
from blueprint.runner import run, scoped

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

_TS = json.dumps({"name": "web", "scripts": {"test": "vitest run"}, "devDependencies": {"vitest": "1", "typescript": "5"}})


def _two_projects(repo: Repo) -> None:
    repo.write("backend/pyproject.toml", '[project]\nname = "a"\nversion = "0"\n')
    repo.write("backend/uv.lock", "version = 1\n")
    repo.write("frontend/package.json", _TS)


def _rows(repo: Repo, where: Path) -> dict[str, str]:
    root, project = locate(where, repo.env)
    return {r.id: r.project for r in scoped(run(root, concern="stack", env=repo.env), project).rows}


def test_from_the_root_every_project_is_judged(repo: Repo) -> None:
    _two_projects(repo)
    assert {p for p in _rows(repo, repo.root).values() if p} == {"backend", "frontend"}


def test_from_a_project_folder_only_that_project_is_judged(repo: Repo) -> None:
    _two_projects(repo)
    rows = _rows(repo, repo.root / "frontend")
    assert rows
    assert set(rows.values()) == {"frontend"}


def test_locate_finds_the_repo_root_and_the_project_folder(repo: Repo) -> None:
    _two_projects(repo)
    assert locate(repo.root, repo.env) == (repo.root.resolve(), ".")
    assert locate(repo.root / "backend", repo.env) == (repo.root.resolve(), "backend")
    repo.write("backend/src/m.py", "x = 1\n")
    assert locate(repo.root / "backend" / "src", repo.env) == (repo.root.resolve(), "backend")


def test_a_single_project_repo_is_never_scoped(repo: Repo) -> None:
    repo.write("package.json", _TS)
    assert locate(repo.root, repo.env) == (repo.root.resolve(), ".")
