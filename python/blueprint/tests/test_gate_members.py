from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.gate_test import is_workspace

from blueprint import render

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


@pytest.mark.parametrize("scope", ["changed", "all"])
def test_deps_from_a_member_checks_the_lock_and_only_that_member(repo: Repo, scope: str) -> None:
    repo.write("justfile", "import '.config/blueprint/base.just'\n")
    repo.write("python/pyproject.toml", '[tool.uv.workspace]\nmembers = ["*"]\n')
    repo.write("python/uv.lock", "")
    for name in ("one", "two"):
        repo.write(f"python/{name}/pyproject.toml", f'[project]\nname = "{name}"\nversion = "0"\n')
        repo.write(f"python/{name}/src/{name}/__init__.py", "")
    render.write(repo.root)
    repo.write_executable(
        "stubs/uv",
        '#!/bin/sh\nif [ "$1" = lock ]; then printf "lock\\n" >> "$JUDGED"; exit 0; fi\nshift\nexec "$@"\n',
    )
    repo.write_executable("stubs/blueprint", f'#!/bin/sh\nexec "{sys.executable}" -m blueprint "$@"\n')
    repo.write_executable("stubs/deptry", _STUBS["deptry"])
    judged = repo.root / "judged.log"
    env = {
        **repo.env,
        "PATH": f"{repo.root / 'stubs'}{os.pathsep}{os.environ['PATH']}",
        "PYTHONPATH": str(Path(render.__file__).parents[1]),
        "JUDGED": str(judged),
    }
    env.pop("GATE_INVOKED_FROM", None)
    done = subprocess.run(["just", "deps", scope], cwd=repo.root / "python/one/src", env=env, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert judged.read_text().splitlines()[0] == "lock"
    assert sorted(judged.read_text().splitlines()[1:]) == (["one", "two"] if scope == "all" else ["one"])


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


@pytest.mark.parametrize("workspace", [False, True])
@pytest.mark.parametrize(
    ("message", "stream", "status"),
    [
        ("Warning: dependency group missing", "stderr", 0),
        ("WARN configuration incomplete", "stdout", 0),
        ("Assuming the corresponding module name of package 'absent' is 'absent'.", "stderr", 0),
        ("Could not parse dependency name from url https://example.invalid/pkg", "stderr", 0),
        ("dependency failed", "stderr", 3),
        ("Success! No dependency issues found.", "stderr", 0),
    ],
)
def test_deps_refuses_warnings_and_keeps_diagnostics(repo: Repo, *, workspace: bool, message: str, stream: str, status: int) -> None:
    repo.write("justfile", "import '.config/blueprint/base.just'\n")
    project = '[project]\nname = "x"\nversion = "0"\n'
    repo.write("pyproject.toml", project)
    repo.write("uv.lock", "")
    if workspace:
        repo.write("packages/kept/pyproject.toml", project)
        repo.write("packages/kept/src/kept/__init__.py", "")
    else:
        repo.write("src/app.py", "value = 1\n")
    render.write(repo.root)
    scripts = {
        "uv": _STUBS["uv"],
        "blueprint": f'#!/bin/sh\nexec "{sys.executable}" -m blueprint "$@"\n',
        "deptry": '#!/bin/sh\nprintf "%s\\n" "$PWD" >> "$JUDGED"\n'
        f'printf "%s\\n" "{message}"' + (" >&2" if stream == "stderr" else "") + f"\nexit {status}\n",
    }
    for name, script in scripts.items():
        repo.write_executable(f"stubs/{name}", script)
    env = {
        **repo.env,
        "PATH": f"{repo.root / 'stubs'}{os.pathsep}{os.environ['PATH']}",
        "PYTHONPATH": str(Path(render.__file__).parents[1]),
        "JUDGED": str(repo.root / "judged.log"),
    }
    done = subprocess.run(["just", "deps", "all"], cwd=repo.root, env=env, capture_output=True, text=True, check=False)
    output = done.stdout + done.stderr
    expected = repo.root / "packages/kept" if workspace else repo.root
    assert (repo.root / "judged.log").read_text().splitlines() == [str(expected)]
    if message.startswith(("Success!", "Assuming the corresponding module name")):
        assert done.returncode == 0, output
    else:
        assert done.returncode != 0, output
        assert message in output
