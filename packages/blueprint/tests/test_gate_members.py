"""The rendered per-package steps take the workspace's members, not every folder under `packages/`.

A package deleted by a merge leaves its ignored files behind (`src/<module>/__pycache__`), and the next `deps-all` in that checkout ran
deptry on the folder and crashed for want of a `[project]` section (2026-12-23).
"""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint import render

if TYPE_CHECKING:
    from blueprint.testing import Repo

# `uv lock --check` passes; `uv run CMD` runs CMD from this PATH, where `deptry` records the folder it judged.
_STUBS = {
    "uv": '#!/bin/sh\n[ "$1" = run ] || exit 0\nshift\nexec "$@"\n',
    "deptry": '#!/bin/sh\nbasename "$PWD" >> "$JUDGED"\n[ -f pyproject.toml ]\n',
}


@pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")
def test_a_folder_a_deleted_package_left_behind_is_not_a_package(repo: Repo) -> None:
    repo.write("justfile", "import '.config/blueprint/base.just'\n")
    repo.write("pyproject.toml", '[project]\nname = "x"\nversion = "0"\n')
    repo.write("uv.lock", "")
    repo.write("packages/kept/pyproject.toml", '[project]\nname = "kept"\nversion = "0"\n')
    repo.write("packages/kept/src/kept/__init__.py", "")
    repo.write("packages/gone/src/gone/__pycache__/__init__.cpython-312.pyc", "")
    render.write(repo.root)
    for name, script in _STUBS.items():
        repo.write(f"stubs/{name}", script)
        (repo.root / "stubs" / name).chmod(0o755)
    judged = repo.root / "judged.log"
    env = {**repo.env, "PATH": f"{repo.root / 'stubs'}{os.pathsep}{os.environ['PATH']}", "JUDGED": str(judged)}
    done = subprocess.run(["just", "deps", "all"], cwd=repo.root, env=env, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert judged.read_text().split() == ["kept"]
