"""ADR 0036: a repo with several project folders renders its gate steps tagged `project:step`; a one-project repo renders as before."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

from blueprint import render

if TYPE_CHECKING:
    from blueprint.testing import Repo

_TS = json.dumps({"name": "web", "scripts": {"test": "vitest run"}, "devDependencies": {"vitest": "1", "typescript": "5"}})


def _python(repo: Repo, folder: str) -> None:
    prefix = f"{folder}/" if folder else ""
    repo.write(f"{prefix}pyproject.toml", '[project]\nname = "a"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write(f"{prefix}uv.lock", "version = 1\n")


def _node(repo: Repo, folder: str) -> None:
    repo.write(f"{folder}/package.json", _TS)
    repo.write(f"{folder}/pnpm-lock.yaml", "")
    repo.write(f"{folder}/tsconfig.json", "{}")
    repo.declare_module(folder)


def _labels(repo: Repo, recipe: str = "steps") -> dict[str, str]:
    base = render.parts(repo.root)[".config/blueprint/base.just"]
    line = next(ln for ln in base.splitlines() if "gate_runner steps" in ln and (recipe == "steps") == ("--all" not in ln))
    return dict(re.findall(r"--label (\S+)=(\S+)", line))


def test_a_one_project_repo_renders_no_label(repo: Repo) -> None:
    _python(repo, "")
    base = render.parts(repo.root)[".config/blueprint/base.just"]
    assert "--label" not in base
    assert "@LABELS@" not in base
    assert "invocation_directory" not in base
    assert "gate_runner steps --runner {{ just_executable() }} {{ names }}" in base


def test_backend_and_frontend_steps_are_tagged_with_their_project(repo: Repo) -> None:
    _python(repo, "backend")
    _node(repo, "frontend")
    labels = _labels(repo)
    assert labels["typecheck"] == "backend:typecheck"
    assert labels["test"] == "backend:test"
    assert labels["frontend::types"] == "frontend:frontend::types"
    assert labels["blueprint"] == "repo:blueprint"
    assert labels["secrets"] == "repo:secrets"


def test_the_root_project_is_named_root(repo: Repo) -> None:
    _python(repo, "")
    _node(repo, "ui")
    labels = _labels(repo)
    assert labels["typecheck"] == "root:typecheck"
    assert labels["ui::types"] == "ui:ui::types"


def test_the_release_gate_tags_its_whole_forms_too(repo: Repo) -> None:
    _python(repo, "backend")
    _node(repo, "frontend")
    repo.write("backend/pyproject.toml", '[project]\nname = "a"\nversion = "0"\n[tool.blueprint.gate]\nrelease-gate = true\n')
    assert _labels(repo, "steps-all")["test-all"] == "backend:test-all"


def test_a_multi_project_gate_is_told_where_it_was_started(repo: Repo) -> None:
    _python(repo, "backend")
    _node(repo, "frontend")
    base = render.parts(repo.root)[".config/blueprint/base.just"]
    assert "--invoked-from {{ invocation_directory() }} --label" in base


def _module_body(repo: Repo, folder: str = "frontend") -> str:
    return render.parts(repo.root)[f".config/blueprint/modules/{folder}.just"]


def test_a_node_module_names_the_python_project_from_its_own_folder(repo: Repo) -> None:
    """A module recipe runs in the node folder, so a sibling python folder is `../backend`, never the repo-root `backend`."""
    _python(repo, "backend")
    _node(repo, "frontend")
    body = _module_body(repo)
    assert "uv run --project ../backend python -I -m blueprint.node_test" in body
    assert "uv run --project ../backend python -I -m blueprint.node_audit --repo .." in body
    assert "--project backend" not in body


def test_a_node_module_beside_a_root_python_project_names_no_project(repo: Repo) -> None:
    """With python at the repo root, `uv run` finds the project in a parent folder by itself."""
    _python(repo, "")
    _node(repo, "ui")
    body = _module_body(repo, "ui")
    assert "uv run python -I -m blueprint.node_test" in body
    assert "--project" not in body
