"""shelf-qoh5.2: the type check reads every Python file by name, a hidden folder and one outside the stack folder included."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint import gate_types

if TYPE_CHECKING:
    from blueprint.testing import Repo

_PYPROJECT = '[project]\nname = "x"\n[tool.pyrefly]\nproject-includes = ["src"]\n'
_WRONG = 'x: int = "a"\n'


def _repo(repo: Repo, folder: str) -> None:
    repo.write(f"{folder}pyproject.toml", _PYPROJECT)
    repo.write(f"{folder}uv.lock", "")
    repo.write(f"{folder}src/a.py", "x = 1\n")


@pytest.mark.parametrize("folder", ["", "backend/"])
@pytest.mark.parametrize("path", ["tools/hooks/hook.py", ".a2kay/jobs/job.py", ".hidden/h.py"])
def test_a_type_error_in_any_folder_fails(repo: Repo, capfd: pytest.CaptureFixture[str], folder: str, path: str) -> None:
    _repo(repo, folder)
    stack = repo.root / folder
    assert gate_types.typecheck(stack, whole=True) == 0
    repo.write(path, _WRONG)
    assert gate_types.typecheck(stack, whole=True) != 0
    shown = capfd.readouterr()
    assert path in shown.out + shown.err


def test_a_module_without_a_project_file_resolves_its_sibling_imports(repo: Repo) -> None:
    _repo(repo, "backend/")
    repo.write("tools/hooks/helper.py", "y: int = 1\n")
    repo.write("tools/hooks/hook.py", "from helper import y\n\nz: int = y\n")
    repo.declare_module("tools/hooks", "python")
    assert gate_types.typecheck(repo.root / "backend", whole=True) == 0


def test_in_a_workspace_only_the_reached_packages_and_the_outside_files_are_read(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _repo(repo, "")
    for name in ("one", "two"):
        repo.write(f"packages/{name}/pyproject.toml", f'[project]\nname = "{name}"\n')
        repo.write(f"packages/{name}/m.py", _WRONG if name == "two" else "x = 1\n")
    repo.write("tools/t.py", "x = 1\n")
    monkeypatch.setattr(gate_types, "_reached_packages", lambda _folder: ["one"])
    assert gate_types.selected(repo.root) == ["packages/one/m.py", "src/a.py", "tools/t.py"]
    assert gate_types.typecheck(repo.root, whole=False) == 0
    assert gate_types.typecheck(repo.root, whole=True) != 0


def test_in_a_workspace_nothing_reached_and_nothing_changed_outside_is_skipped(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _repo(repo, "")
    repo.write("packages/one/pyproject.toml", '[project]\nname = "one"\n')
    repo.write("packages/one/m.py", "x = 1\n")
    monkeypatch.setattr(gate_types, "_reached_packages", lambda _folder: [])
    monkeypatch.setattr(gate_types, "_changed", lambda _folder: [])
    assert gate_types.selected(repo.root) == []
    monkeypatch.setattr(gate_types, "_changed", lambda _folder: ["src/a.py"])
    assert gate_types.selected(repo.root) == ["src/a.py"]
