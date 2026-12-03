"""`stack.pytest-temp-base`: a pytest temp base with many files slows every pytest session start (shelf-d4qu)."""

from __future__ import annotations

import getpass
import os
from typing import TYPE_CHECKING

from blueprint.concerns.python.pytest_temp import count_files
from blueprint.model import Verdict
from blueprint.runner import run, run_audit

if TYPE_CHECKING:
    from pathlib import Path

    import pytest
    from blueprint.testing import Repo

_ROW = "stack.pytest-temp-base"


def _row(repo: Repo, tmp: Path, *, files: int, threshold: int = 50):
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write("uv.lock", "version = 1\n")
    repo.write("src/app/__init__.py", "")
    repo.write("tests/test_app.py", "")
    base = tmp / f"pytest-of-{getpass.getuser()}" / "pytest-3"
    base.mkdir(parents=True)
    for i in range(files):
        (base / f"f{i}").write_text("")
    env = {**repo.env, "TMPDIR": str(tmp), "BLUEPRINT_PYTEST_TEMP_FILES": str(threshold)}
    return {r.id: r for r in run_audit(repo.root, concern="stack", env=env).rows}[_ROW]


def test_a_small_temp_base_passes(repo: Repo, tmp_path: Path) -> None:
    assert _row(repo, tmp_path / "t", files=5).verdict is Verdict.PASSING


def test_a_temp_base_over_the_threshold_fails_with_the_clear_command(repo: Repo, tmp_path: Path) -> None:
    row = _row(repo, tmp_path / "t", files=60)
    assert row.verdict is Verdict.FAILING
    assert f"pytest-of-{getpass.getuser()}" in row.evidence
    assert "rm -rf" in row.remediation


def test_the_row_is_left_out_of_the_per_commit_run(repo: Repo, tmp_path: Path) -> None:
    _row(repo, tmp_path / "t", files=1)
    assert _ROW not in {r.id for r in run(repo.root, concern="stack", env=repo.env).rows}


def test_a_directory_pruned_mid_walk_counts_as_empty(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "kept").mkdir()
    (tmp_path / "kept" / "f").write_text("")
    (tmp_path / "pruned").mkdir()
    real = os.scandir

    def scandir(path: str | os.PathLike[str]):
        if os.fspath(path).endswith("pruned"):
            raise FileNotFoundError(path)
        return real(path)

    monkeypatch.setattr(os, "scandir", scandir)
    assert count_files(tmp_path, 100) == 1
