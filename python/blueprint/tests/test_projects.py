from __future__ import annotations

import json
import os
import re
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint.projects import discover, locate, python_members

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

_PYPROJECT = '[project]\nname = "{name}"\nversion = "0"\n'
_UV_ROOT = _PYPROJECT.format(name="root") + '\n[tool.uv.workspace]\nmembers = ["packages/*"]\n'


def _py(repo: Repo, folder: str, name: str = "x") -> None:
    repo.write(f"{folder}pyproject.toml", _PYPROJECT.format(name=name))


def _folders(repo: Repo) -> list[str]:
    return [p.folder for p in discover(repo.root)]


def test_a_single_project_is_the_root(repo: Repo) -> None:
    _py(repo, "")
    assert _folders(repo) == ["."]


@pytest.mark.parametrize("manifest", ["pyproject.toml", "Cargo.toml", "package.json"])
def test_an_unreadable_workspace_declaration_cannot_become_a_non_workspace(repo: Repo, manifest: str) -> None:
    repo.write(manifest, "{broken")
    with pytest.raises(ValueError, match=re.escape(manifest)):
        discover(repo.root)


def test_backend_and_frontend_are_two_projects_found_by_manifest(repo: Repo) -> None:
    _py(repo, "backend/")
    repo.write("frontend/package.json", json.dumps({"name": "web"}))
    found = {p.folder: p.languages for p in discover(repo.root)}
    assert found == {"backend": ("python",), "frontend": ("node",)}


def test_a_folder_with_two_manifests_is_one_project(repo: Repo) -> None:
    _py(repo, "")
    repo.write("package.json", json.dumps({"name": "css"}))
    assert [(p.folder, p.languages) for p in discover(repo.root)] == [(".", ("python", "node"))]


def test_a_uv_workspace_has_a_project_per_member(repo: Repo) -> None:
    repo.write("pyproject.toml", _UV_ROOT)
    _py(repo, "packages/a/", "a")
    _py(repo, "packages/b/", "b")
    found = {p.folder: p.workspace for p in discover(repo.root)}
    assert found == {".": "", "packages/a": ".", "packages/b": "."}


def test_language_workspace_discovers_direct_members(repo: Repo) -> None:
    repo.write("python/pyproject.toml", '[tool.uv.workspace]\nmembers=["*"]\nexclude=["ignored"]\n')
    _py(repo, "python/a/", "a")
    _py(repo, "python/ignored/", "ignored")
    found = {p.folder: p.workspace for p in discover(repo.root)}
    assert found == {"python": "", "python/a": "python", "python/ignored": ""}


@pytest.mark.parametrize(("folder", "members"), [("", "packages/"), ("python/", "")])
def test_python_members_map_directory_names_to_declared_paths(repo: Repo, folder: str, members: str) -> None:
    repo.write(
        f"{folder}pyproject.toml",
        f'[tool.uv.workspace]\nmembers=["{members}*"]\nexclude=["{members}ignored"]\n',
    )
    _py(repo, f"{folder}{members}one/", "distribution-name")
    _py(repo, f"{folder}{members}ignored/", "ignored")
    assert python_members(repo.root / folder) == {"one": f"{members}one"}


def test_a_pnpm_workspace_has_a_project_per_member(repo: Repo) -> None:
    repo.write("package.json", json.dumps({"name": "root", "private": True}))
    repo.write("pnpm-workspace.yaml", "packages:\n  - 'apps/*'\n  - \"libs/ui\"\n# a comment\n")
    for folder in ("apps/web", "apps/admin", "libs/ui", "libs/other"):
        repo.write(f"{folder}/package.json", json.dumps({"name": folder}))
    found = {p.folder: p.workspace for p in discover(repo.root)}
    assert found == {".": "", "apps/web": ".", "apps/admin": ".", "libs/ui": ".", "libs/other": ""}


def test_an_npm_workspaces_list_names_the_members(repo: Repo) -> None:
    repo.write("package.json", json.dumps({"name": "root", "workspaces": ["packages/*"]}))
    repo.write("packages/a/package.json", json.dumps({"name": "a"}))
    assert {p.folder: p.workspace for p in discover(repo.root)} == {".": "", "packages/a": "."}


def test_a_cargo_workspace_and_a_go_module_are_projects(repo: Repo) -> None:
    repo.write("Cargo.toml", '[workspace]\nmembers = ["crates/*"]\n')
    repo.write("crates/core/Cargo.toml", '[package]\nname = "core"\n')
    repo.write("tools/go.mod", "module tools\n")
    found = {p.folder: p.languages for p in discover(repo.root)}
    assert found == {".": ("rust",), "crates/core": ("rust",), "tools": ("go",)}


def test_a_packages_folder_outside_a_workspace_fixtures_and_dependencies_are_not_projects(repo: Repo) -> None:
    _py(repo, "")
    _py(repo, "packages/lib/")
    _py(repo, "tests/fixtures/sample/")
    _py(repo, "examples/demo/")
    _py(repo, "node_modules/dep/")
    assert _folders(repo) == ["."]


def test_a_path_the_repo_declared_throwaway_is_not_a_project(repo: Repo) -> None:
    _py(repo, "backend/")
    _py(repo, "scratch/")
    assert [p.folder for p in discover(repo.root, skip=("scratch",))] == ["backend"]


def test_locate_keeps_trailing_whitespace_of_the_top_level_folder(tmp_path: Path) -> None:
    root = tmp_path / "padded "
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True, timeout=30)
    (root / "sub").mkdir()
    assert locate(root / "sub", dict(os.environ)) == (root.resolve(), ".")
