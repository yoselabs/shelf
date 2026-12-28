from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint import floor

if TYPE_CHECKING:
    from blueprint.testing import Repo


_PROJECT = '[project]\nname = "c"\nversion = "0.1.0"\n\n'
_RUFF = '[tool.ruff]\nextend = ".config/blueprint/ruff.base.toml"\n'
_PYREFLY = '[tool.pyrefly]\nextends = ".config/blueprint/pyrefly.base.toml"\n'


def _target_consumer(repo: Repo, *, ruff: str = _RUFF, pyrefly: str = _PYREFLY) -> None:
    for path, text in floor.rendered().items():
        repo.write(path, text)
    repo.write("pyproject.toml", _PROJECT + ruff + pyrefly)
    repo.write("src/c/__init__.py", "")


def _target_problems(repo: Repo) -> str:
    return "\n".join(floor.problems(repo.root, date(2026, 12, 25)))


def _target_approve(repo: Repo, rule: str, file: str) -> None:
    repo.write(
        ".config/blueprint.toml",
        f'[[approval]]\nrule = "{rule}"\nfile = "{file}"\nreason = "why"\ndecided_by = "owner"\nconfirmed_on = 2026-12-25\n',
    )


@pytest.mark.parametrize(("tool", "key", "target"), [("ruff", "target-version", "py311"), ("pyrefly", "python-version", "3.11")])
@pytest.mark.parametrize("location", ["pyproject.toml", "standalone", "backend/pyproject.toml"])
def test_a_python_target_below_the_project_minimum_needs_owner_approval(
    repo: Repo, tool: str, key: str, target: str, location: str
) -> None:
    _target_consumer(repo)
    folder = "backend/" if location.startswith("backend/") else ""
    manifest = f"{folder}pyproject.toml"
    text = (repo.root / "pyproject.toml").read_text().replace("[project]\n", '[project]\nrequires-python = ">=3.12"\n')
    if folder:
        repo.write("pyproject.toml", "")
        repo.write("src/c/__init__.py", "")
        text = text.replace('".config/', '"../.config/')
        repo.write(f"{folder}app.py", "")
    path = f"{tool}.toml" if location == "standalone" else manifest
    if location == "standalone":
        header = f"[tool.{tool}]\n"
        start = text.index(header)
        end = text.find("[", start + len(header))
        end = len(text) if end < 0 else end
        repo.write(path, text[start + len(header) : end] + f'{key} = "{target}"\n')
        text = text[:start] + text[end:]
    else:
        text = text.replace(f"[tool.{tool}]\n", f'[tool.{tool}]\n{key} = "{target}"\n')
    repo.write(manifest, text)
    assert f"{tool}.{key}" in _target_problems(repo)
    _target_approve(repo, f"floor:{tool}.{key}", path)
    assert f"{tool}.{key}" not in _target_problems(repo)


@pytest.mark.parametrize(("ruff", "pyrefly"), [("py312", "3.12"), ("py313", "3.13"), ("py310", "3.10")])
def test_python_targets_at_or_above_the_project_minimum_are_free(repo: Repo, ruff: str, pyrefly: str) -> None:
    _target_consumer(repo, ruff=_RUFF + f'target-version = "{ruff}"\n', pyrefly=_PYREFLY + f'python-version = "{pyrefly}"\n')
    path = repo.root / "pyproject.toml"
    path.write_text(path.read_text().replace("[project]\n", '[project]\nrequires-python = ">=3.10"\n'))
    assert _target_problems(repo) == ""


def test_a_virtual_workspace_target_uses_its_members_minimum(repo: Repo) -> None:
    _target_consumer(repo, ruff=_RUFF + 'target-version = "py311"\n')
    path = repo.root / "pyproject.toml"
    path.write_text(path.read_text().replace(_PROJECT, '[tool.uv.workspace]\nmembers = ["packages/*"]\n'))
    repo.write("packages/p/pyproject.toml", _PROJECT.replace("[project]\n", '[project]\nrequires-python = ">=3.12"\n'))
    repo.write("packages/p/src/p/__init__.py", "")
    assert "ruff.target-version" in _target_problems(repo)
