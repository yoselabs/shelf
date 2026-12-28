from __future__ import annotations

import os
import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint import render
from blueprint.gate_test import is_workspace

if TYPE_CHECKING:
    from blueprint.testing import Repo

_STUBS = {
    "uv": '#!/bin/sh\n[ "$1" = run ] || exit 0\nshift\nexec "$@"\n',
    "deptry": '#!/bin/sh\nbasename "$PWD" >> "$JUDGED"\n[ -f pyproject.toml ]\n',
}


def test_direct_children_of_a_language_workspace_are_packages(repo: Repo) -> None:
    repo.write("python/pyproject.toml", '[tool.uv.workspace]\nmembers = ["*"]\n')
    repo.write("python/one/pyproject.toml", '[project]\nname="one"\nversion="0"\n')
    assert is_workspace(repo.root / "python")


@pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")
@pytest.mark.parametrize(("folder", "members"), [("", "packages/"), ("python/", "")])
def test_a_folder_a_deleted_package_left_behind_is_not_a_package(repo: Repo, folder: str, members: str) -> None:
    repo.write("justfile", "import '.config/blueprint/base.just'\n")
    repo.write(f"{folder}pyproject.toml", f'[project]\nname = "x"\nversion = "0"\n[tool.uv.workspace]\nmembers=["{members}*"]\n')
    repo.write(f"{folder}uv.lock", "")
    repo.write(f"{folder}{members}kept/pyproject.toml", '[project]\nname = "kept"\nversion = "0"\n')
    repo.write(f"{folder}{members}kept/src/kept/__init__.py", "")
    repo.write(f"{folder}{members}gone/src/gone/__pycache__/__init__.cpython-312.pyc", "")
    render.write(repo.root)
    for name, script in _STUBS.items():
        repo.write(f"stubs/{name}", script)
        (repo.root / "stubs" / name).chmod(0o755)
    judged = repo.root / "judged.log"
    env = {**repo.env, "PATH": f"{repo.root / 'stubs'}{os.pathsep}{os.environ['PATH']}", "JUDGED": str(judged)}
    done = subprocess.run(["just", "deps", "all"], cwd=repo.root, env=env, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert judged.read_text().split() == ["kept"]
