"""A worktree is read only through the layout git writes: every way an author can redirect the pointer is refused."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest

from git_porcelain import Checkout, Identity, NotListed, RealRepo, Redirected, WorktreeProblem
from git_porcelain.testing import FakeRepo, apply_hermetic_env, git
from git_porcelain.worktree_inspect import pointer

if TYPE_CHECKING:
    from pathlib import Path

_ME = Identity("T", "t@example.invalid")


@pytest.fixture
def slot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[RealRepo, Path]:
    apply_hermetic_env(monkeypatch, identity=_ME, home=tmp_path / "home")
    main = tmp_path / "main"
    main.mkdir()
    git(main, "init", "-q", "-b", "main")
    (main / "a").write_text("1", encoding="utf-8")
    git(main, "add", "a")
    git(main, "commit", "-q", "-m", "root")
    git(main, "worktree", "add", "-q", "-b", "task/x", str(tmp_path / "slot"))
    return RealRepo(main, ambient=dict(os.environ)), (tmp_path / "slot").resolve()


def test_a_slot_is_read_and_its_problems_are_named_in_order(slot: tuple[RealRepo, Path]) -> None:
    repo, path = slot
    found = repo.worktree(path).inspect()
    assert isinstance(found, Checkout)
    assert found.problem("task/x") is None
    assert found.problem("task/y") is WorktreeProblem.BRANCH
    assert found.problem("task/x", at="0" * 40) is WorktreeProblem.HEAD_MOVED
    (path / "a").write_text("2", encoding="utf-8")
    dirty = repo.worktree(path).inspect()
    assert isinstance(dirty, Checkout)
    assert dirty.problem("task/x") is WorktreeProblem.DIRTY
    assert dirty.gitdir == found.gitdir


def test_a_pointer_to_another_repository_is_redirected(slot: tuple[RealRepo, Path], tmp_path: Path) -> None:
    repo, path = slot
    other = tmp_path / "other"
    other.mkdir()
    git(other, "init", "-q", "-b", "main")
    (other / "b").write_text("1", encoding="utf-8")
    git(other, "add", "b")
    git(other, "commit", "-q", "-m", "r")
    git(other, "worktree", "add", "-q", "-b", "t", str(tmp_path / "slot2"))
    (path / ".git").write_text((tmp_path / "slot2" / ".git").read_text(encoding="utf-8"), encoding="utf-8")
    assert isinstance(repo.worktree(path).inspect(), Redirected)


def test_a_symlinked_or_missing_or_oversized_pointer_is_redirected(slot: tuple[RealRepo, Path], tmp_path: Path) -> None:
    repo, path = slot
    pointing = (path / ".git").read_text(encoding="utf-8")
    (path / ".git").unlink()
    (tmp_path / "real-pointer").write_text(pointing, encoding="utf-8")
    (path / ".git").symlink_to(tmp_path / "real-pointer")
    assert isinstance(pointer(path), Redirected)
    (path / ".git").unlink()
    assert isinstance(pointer(path), Redirected)
    (path / ".git").write_text(pointing + " " * 5000, encoding="utf-8")
    assert isinstance(pointer(path), Redirected)
    assert isinstance(repo.worktree(path).inspect(), Redirected)


def test_the_fake_reads_the_same_facts(tmp_path: Path) -> None:
    repo = FakeRepo.init(tmp_path / "r")
    wt = repo.worktree(repo.path)
    wt.write_file("a", "1")
    wt.record("root", paths="own")
    found = wt.inspect()
    assert isinstance(found, Checkout)
    assert (found.branch, found.dirty) == ("main", False)
    assert isinstance(repo.worktree(tmp_path / "nowhere").inspect(), NotListed)


def test_local_parents_and_children_are_collisions_for_a_fake_that_holds_them(tmp_path: Path) -> None:
    repo = FakeRepo.init(tmp_path / "r")
    wt = repo.worktree(repo.path)
    wt.write_file("a", "1")
    wt.record("root", paths="own")
    wt.checkout_new("task")
    wt.checkout("main")
    wt.checkout_new("Task/tl-1")
    assert repo.ref_collisions("refs/heads/task/tl-1") == ("refs/heads/Task/tl-1", "refs/heads/task")
