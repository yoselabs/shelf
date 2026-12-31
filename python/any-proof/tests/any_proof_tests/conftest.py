from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from any_proof import GitRepo
from any_proof.testing import git

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", "/dev/null")
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    (root / "src").mkdir()
    (root / "src" / "a.txt").write_text("one")
    (root / "docs.txt").write_text("docs")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    git(root, "checkout", "-q", "-b", "feature")
    (root / "src" / "a.txt").write_text("two")
    git(root, "commit", "-q", "-am", "feature work")
    return root


@pytest.fixture
def gitrepo(repo: Path, tmp_path: Path) -> GitRepo:
    return GitRepo(repo, tmp_path / "scratch")
