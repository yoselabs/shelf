from __future__ import annotations

import threading
from typing import TYPE_CHECKING

import pytest

from any_slot import DirtySlotError, Pool, Save, SaveFailedError

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


def _work(slot: Path, git: Callable[..., str]) -> None:
    git(slot, "checkout", "-q", "-b", "work/run-1")
    (slot / "b.txt").write_text("committed", encoding="utf-8")
    git(slot, "add", "b.txt")
    git(slot, "commit", "-qm", "step one")
    (slot / "a.txt").write_text("edited", encoding="utf-8")
    (slot / "staged.txt").write_text("staged", encoding="utf-8")
    git(slot, "add", "staged.txt")
    (slot / "new.txt").write_text("untracked", encoding="utf-8")


def _same_work(slot: Path, git: Callable[..., str]) -> None:
    assert git(slot, "symbolic-ref", "HEAD") == "refs/heads/work/run-1"
    assert git(slot, "log", "-1", "--format=%s") == "step one"
    assert git(slot, "status", "--porcelain").splitlines() == [" M a.txt", "A  staged.txt", "?? new.txt"]
    assert (slot / "a.txt").read_text(encoding="utf-8") == "edited"
    assert (slot / "new.txt").read_text(encoding="utf-8") == "untracked"


def test_paused_work_comes_back_exactly_in_another_slot(pool: Pool, git: Callable[..., str]) -> None:
    first = pool.acquire("run-1", "main", ticket="T-1")
    _work(first.path, git)
    first.finish(Save.PAUSE)
    with pool.acquire("run-2", "main") as taken, pool.resume("run-1", "main") as back:
        assert back.name != taken.name
        assert back.restored
        _same_work(back.path, git)
        pool.settled("run-1")
        (back.path / "new.txt").unlink()
        git(back.path, "reset", "-q", "--hard")
    assert pool.saved() == ()


def test_work_comes_back_onto_its_own_base_after_main_moved_on(pool: Pool, repo: Path, git: Callable[..., str]) -> None:
    first = pool.acquire("run-1", "main")
    _work(first.path, git)
    first.finish(Save.PAUSE)
    (repo / "c.txt").write_text("later", encoding="utf-8")
    git(repo, "add", "c.txt")
    git(repo, "commit", "-qm", "later")
    with pool.resume("run-1", "main") as back:
        _same_work(back.path, git)
        assert not (back.path / "c.txt").exists()
        pool.settled("run-1")
        (back.path / "new.txt").unlink()
        git(back.path, "reset", "-q", "--hard")


def test_the_base_survives_deleting_the_branch_and_collecting_garbage(pool: Pool, repo: Path, git: Callable[..., str]) -> None:
    first = pool.acquire("run-1", "main")
    _work(first.path, git)
    first.finish(Save.PAUSE)
    pool.acquire("run-0", "main").finish()
    git(repo, "branch", "-D", "work/run-1")
    git(repo, "reflog", "expire", "--expire=now", "--all")
    git(repo, "gc", "-q", "--prune=now")
    with pool.resume("run-1", "main") as back:
        assert (back.path / "b.txt").read_text(encoding="utf-8") == "committed"
        pool.settled("run-1")
        (back.path / "new.txt").unlink()
        git(back.path, "reset", "-q", "--hard")


def test_the_latest_work_of_a_ticket_can_be_restored_by_asking_for_it(pool: Pool, git: Callable[..., str]) -> None:
    first = pool.acquire("run-1", "main", ticket="T-1")
    _work(first.path, git)
    first.finish(Save.KEEP)
    with pool.acquire("run-2", "main", ticket="T-1", restore="latest") as next_run:
        assert next_run.restored
        assert next_run.saved[0].run == "run-1"
        _same_work(next_run.path, git)
        (next_run.path / "new.txt").unlink()
        git(next_run.path, "reset", "-q", "--hard")


def test_asking_for_latest_with_nothing_saved_gives_a_clean_slot(pool: Pool) -> None:
    with pool.acquire("run-2", "main", ticket="T-9", restore="latest") as slot:
        assert not slot.restored


def test_saving_twice_for_one_run_keeps_both(pool: Pool) -> None:
    for number in (1, 2):
        slot = pool.acquire("run-1", "main", ticket="T-1")
        (slot.path / "w.txt").write_text(str(number), encoding="utf-8")
        slot.finish(Save.PAUSE)
    assert [work.ref.rsplit("/", 1)[1] for work in pool.saved()] == ["1", "2"]


def test_simultaneous_saves_never_share_a_reference(pool: Pool) -> None:
    slots = [pool.acquire(f"run-{n}", "main", ticket="T-1") for n in (1, 2)]
    for slot in slots:
        (slot.path / "w.txt").write_text(slot.owner, encoding="utf-8")
    threads = [threading.Thread(target=slot.finish, args=(Save.PAUSE,)) for slot in slots]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len({work.ref for work in pool.saved()}) == 2


def test_ignored_files_are_not_saved_unless_asked_for(pool: Pool, git: Callable[..., str], repo: Path) -> None:
    slot = pool.acquire("run-1", "main", ticket="T-1")
    (slot.path / ".venv" / "cache").write_text("big", encoding="utf-8")
    (slot.path / "w.txt").write_text("work", encoding="utf-8")
    slot.finish(Save.PAUSE)
    (saved,) = pool.saved()
    files = git(repo, "ls-tree", "-r", "--name-only", saved.ref).splitlines()
    assert "w.txt" in files
    assert ".venv/cache" not in files


def test_nested_repositories_are_saved_as_files_and_the_slot_stays_dirty(pool: Pool, git: Callable[..., str]) -> None:
    slot = pool.acquire("run-1", "main", ticket="T-1")
    nested = slot.path / "inner"
    nested.mkdir()
    git(nested, "init", "-q")
    (nested / "f.txt").write_text("inside", encoding="utf-8")
    git(nested, "add", "f.txt")
    git(nested, "commit", "-qm", "inner")
    (nested / "g.txt").write_text("loose", encoding="utf-8")
    with pytest.raises(DirtySlotError):
        slot.finish(Save.KEEP)
    (saved,) = pool.saved()
    assert "inner/g.txt" in git(slot.path, "ls-tree", "-r", "--name-only", saved.ref)


def test_unmerged_paths_make_the_save_fail_and_touch_nothing(pool: Pool, git: Callable[..., str]) -> None:
    slot = pool.acquire("run-1", "main", ticket="T-1")
    git(slot.path, "checkout", "-q", "-b", "left")
    (slot.path / "a.txt").write_text("left", encoding="utf-8")
    git(slot.path, "commit", "-qam", "left")
    git(slot.path, "checkout", "-q", "-b", "right", "main")
    (slot.path / "a.txt").write_text("right", encoding="utf-8")
    git(slot.path, "commit", "-qam", "right")
    with pytest.raises(Exception, match=r"conflict|merge"):
        git(slot.path, "merge", "left")
    with pytest.raises(SaveFailedError):
        slot.finish(Save.PAUSE)
    assert "<<<<<<<" in (slot.path / "a.txt").read_text(encoding="utf-8")
    assert pool.saved() == ()
