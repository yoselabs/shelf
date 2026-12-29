from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest

from blueprint import gate_hook, gate_py

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

_PYPROJECT = """\
[project]
name = "x"

[tool.ruff]
extend-exclude = ["gen"]
force-exclude = true

[tool.ruff.lint]
select = ["F"]
"""

_UNUSED = "import os\n"
_PLACES = [
    "tools/hooks/hook.py",
    ".a2kay/jobs/job.py",
    ".hidden/h.py",
    "tools/pkg/__main__.py",
    "bin/tool",
    "gen/excluded.py",
]


def _text(path: str) -> str:
    return "#!/usr/bin/env python3\n" + _UNUSED if path == "bin/tool" else _UNUSED


def _repo(repo: Repo, folder: str = "") -> Path:
    repo.write(f"{folder}pyproject.toml", _PYPROJECT)
    repo.write(f"{folder}uv.lock", "")
    repo.write(f"{folder}src/a.py", "x = 1\n")
    return repo.root / folder


def _push(repo: Repo, tmp_path: Path) -> None:
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True, timeout=60)
    repo.commit()
    repo.git("remote", "add", "origin", str(remote))
    repo.git("push", "-q", "-u", "origin", "main")


@pytest.mark.long
@pytest.mark.parametrize("folder", ["", "backend/"])
def test_lint_reads_the_file(repo: Repo, capfd: pytest.CaptureFixture[str], folder: str) -> None:
    stack = _repo(repo, folder)
    assert gate_py.lint(stack) == 0
    for path in _PLACES:
        repo.write(path, _text(path))
    assert gate_py.lint(stack) != 0
    shown = capfd.readouterr().out
    assert all(path in shown for path in _PLACES)


@pytest.mark.long
def test_the_changed_form_and_the_commit_hook_read_the_file(repo: Repo, tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    pytest.importorskip("gate_runner")
    stack = _repo(repo, "backend/")
    _push(repo, tmp_path)
    for path in _PLACES:
        repo.write(path, _text(path))
    assert gate_py.lint_changed(stack) != 0
    shown = capfd.readouterr().out
    assert all(path in shown for path in _PLACES)
    repo.git("add", "-A")
    assert gate_hook.run(repo.root, repo.env) != 0
    shown = capfd.readouterr().out
    assert all(path in shown for path in _PLACES)


def test_spelling_reads_every_code_file(repo: Repo, capfd: pytest.CaptureFixture[str]) -> None:
    stack = _repo(repo, "backend/")
    paths = [*_PLACES[:4], "tools/hooks/run.sh", "web/x.js"]
    for path in paths:
        repo.write(path, "# a " + "re" + "cie" + "ve typo\n")
    assert gate_py.spell(stack) != 0
    shown = capfd.readouterr().out
    assert shown.count("==>") == len(paths)
    assert all(path in shown for path in paths)


def test_format_writes_every_python_file(repo: Repo) -> None:
    stack = _repo(repo, "backend/")
    planted = repo.write(".hidden/h.py", "x=1\n")
    assert gate_py.format_(stack) == 0
    assert planted.read_text() == "x = 1\n"


def test_the_owners_exception_is_read_by_no_linter(repo: Repo) -> None:
    stack = _repo(repo)
    repo.write("kept/bad.py", _UNUSED)
    repo.write(
        ".config/blueprint.toml",
        '[[override]]\nid = "gate.code-owned"\nscope = "kept/*"\nreason = "generated"\nexpires = 2999-01-01\n'
        'decided_by = "owner"\nconfirmed_on = 2026-01-01\n',
    )
    assert gate_py.lint(stack) == 0
