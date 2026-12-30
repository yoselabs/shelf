from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.runner import run

from blueprint import init, pinned_render, profile, render

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "layout.no-stray-pyproject"


@pytest.mark.parametrize("folder", ["checks", ".config/checks"])
def test_a_blueprint_pin_project_is_not_python_application_code(repo: Repo, folder: str) -> None:
    repo.write("package.json", '{"name":"web","dependencies":{"express":"5"}}')
    repo.write(
        f"{folder}/pyproject.toml",
        '[project]\nname="repo-checks"\nversion="0"\n[dependency-groups]\ndev=["blueprint"]\n[tool.uv.sources]\n'
        'blueprint={git="https://github.com/yoselabs/shelf",subdirectory="python/blueprint",tag="blueprint-v0.54.0"}\n',
    )
    assert _row(repo).verdict is Verdict.PASSING
    assert not {"python", "python-uv"} & set(profile.detect_stacks(repo.root))
    assert profile.python_stack_folder(repo.root) == folder
    assert f"uv run --project {folder} " in render.parts(repo.root)[".config/blueprint/base.just"]
    assert pinned_render.command(repo.root) == ("uv", "run", "--project", folder, "--frozen", "blueprint", "gate", "render")
    before = (repo.root / folder / "pyproject.toml").read_bytes()
    assert isinstance(init.render_plan(repo.root, repo.env, frozenset()), list)
    assert (repo.root / folder / "pyproject.toml").read_bytes() == before
    assert not (repo.root / ("checks" if folder.startswith(".") else ".config/checks")).exists()


_PYPROJECT = '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'


def _row(repo: Repo):
    rows = {r.id: r for r in run(repo.root, concern="layout", env=repo.env, today=date(2026, 12, 1)).rows}
    return rows[_ROW]


def test_a_pyproject_with_python_code_passes(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYPROJECT)
    repo.write("src/app/__init__.py", "")
    assert _row(repo).verdict is Verdict.PASSING


def test_a_pyproject_with_no_python_code_fails_naming_the_removal(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYPROJECT)
    repo.write("package.json", '{"name": "web"}')
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "pyproject.toml" in row.evidence
    assert "git rm" in row.remediation


def test_a_code_base_under_any_folder_name_is_one_vertical(repo: Repo) -> None:
    repo.write("service/pyproject.toml", _PYPROJECT)
    repo.write("service/app/main.py", "")
    assert _row(repo).verdict is Verdict.PASSING


def test_a_workspace_root_passes_when_a_member_holds_code(repo: Repo) -> None:
    repo.write("pyproject.toml", '[tool.uv.workspace]\nmembers = ["packages/*"]\n')
    repo.write("packages/a/pyproject.toml", _PYPROJECT)
    repo.write("packages/a/src/a/__init__.py", "")
    assert _row(repo).verdict is Verdict.PASSING


def test_no_pyproject_is_not_applicable(repo: Repo) -> None:
    repo.write("package.json", '{"name": "web"}')
    assert _row(repo).verdict is Verdict.NOT_APPLICABLE
