"""The platform's trailers on the boundary commit, parsed by git itself."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest

from git_porcelain import Identity, Marked, RealRepo, Unmoved
from git_porcelain.testing import apply_hermetic_env, git

if TYPE_CHECKING:
    from pathlib import Path


def test_git_parses_the_trailers_the_platform_wrote_and_the_tree_is_untouched(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    apply_hermetic_env(monkeypatch, identity=Identity("T", "t@example.invalid"), home=tmp_path / "home")
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "a").write_text("1", encoding="utf-8")
    git(tmp_path, "add", "a")
    git(tmp_path, "commit", "-q", "-m", "root")
    before = git(tmp_path, "rev-parse", "HEAD").strip()
    (tmp_path / "b").write_text("2", encoding="utf-8")
    git(tmp_path, "add", "b")
    git(tmp_path, "commit", "-q", "-m", "work\n\nwhy: a body\nthat is two lines")
    tree = git(tmp_path, "rev-parse", "HEAD^{tree}").strip()
    wt = RealRepo(tmp_path, ambient=dict(os.environ)).worktree(tmp_path)
    marked = wt.mark_head([("Co-Authored-By", "bot <bot@example.invalid>"), ("Platform-Run", "r-1")], before)
    assert isinstance(marked, Marked)
    assert git(tmp_path, "log", "-1", "--format=%(trailers:only,unfold)").split("\n")[:2] == [
        "Co-Authored-By: bot <bot@example.invalid>",
        "Platform-Run: r-1",
    ]
    assert git(tmp_path, "rev-parse", "HEAD^{tree}").strip() == tree
    assert git(tmp_path, "rev-list", "--count", "HEAD").strip() == "2"  # amended in place, no commit invented
    assert isinstance(wt.mark_head([("Platform-Run", "r-1")], git(tmp_path, "rev-parse", "HEAD").strip()), Unmoved)


def test_a_dirty_tree_is_a_programming_error_not_an_amend(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    apply_hermetic_env(monkeypatch, identity=Identity("T", "t@example.invalid"), home=tmp_path / "home")
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "a").write_text("1", encoding="utf-8")
    git(tmp_path, "add", "a")
    git(tmp_path, "commit", "-q", "-m", "root")
    (tmp_path / "a").write_text("2", encoding="utf-8")
    wt = RealRepo(tmp_path, ambient=dict(os.environ)).worktree(tmp_path)
    with pytest.raises(ValueError, match="equal to HEAD"):
        wt.mark_head([("A", "1")], None)
