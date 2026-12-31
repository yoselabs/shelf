from __future__ import annotations

import subprocess
import sys
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from any_slot import Config, DirtySlotError, KeptLimitError, NoFreeSlotError, NotConfirmedError, Pool, Save, SlotReusedError

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path


def _states(pool: Pool) -> list[str]:
    return [info.state for info in pool.slots()]


def test_slots_are_created_on_demand_up_to_the_limit_and_never_shared(pool: Pool) -> None:
    first = pool.acquire("run-1", "main")
    second = pool.acquire("run-2", "main")
    assert first.path != second.path
    assert _states(pool) == ["acquired", "acquired"]
    with pytest.raises(NoFreeSlotError):
        pool.acquire("run-3", "main")
    first.finish()
    assert pool.acquire("run-4", "main").path == first.path


def test_a_new_slot_is_prepared_and_the_checkout_is_clean(pool: Pool) -> None:
    with pool.acquire("run-1", "main") as slot:
        assert (slot.path / ".venv" / "ok").read_text(encoding="utf-8") == "installed"
        assert (slot.path / "a.txt").read_text(encoding="utf-8") == "one"
    assert _states(pool) == ["ready"]


def test_a_slot_is_moved_to_the_requested_commit(pool: Pool, repo: Path, git: Callable[..., str]) -> None:
    (repo / "a.txt").write_text("two", encoding="utf-8")
    git(repo, "commit", "-qam", "second")
    with pool.acquire("run-1", "main") as slot:
        assert (slot.path / "a.txt").read_text(encoding="utf-8") == "two"
    with pool.acquire("run-2", "HEAD~1") as slot:
        assert (slot.path / "a.txt").read_text(encoding="utf-8") == "one"


def test_leftovers_block_the_release_and_stay_in_place(make: Callable[[Config | None], Pool], config: Config) -> None:
    pool = make(replace(config, max_slots=1))
    slot = pool.acquire("run-1", "main", ticket="T-1")
    (slot.path / "stray.txt").write_text("work", encoding="utf-8")
    with pytest.raises(DirtySlotError) as caught:
        slot.finish()
    assert caught.value.files == ("stray.txt",)
    assert (slot.path / "stray.txt").read_text(encoding="utf-8") == "work"
    (info,) = pool.slots()
    assert (info.state, info.files, info.owner, info.ticket) == ("dirty", ("stray.txt",), "run-1", "T-1")
    with pytest.raises(NoFreeSlotError) as refused:
        pool.acquire("run-2", "main")
    assert "slot-1 is dirty" in refused.value.reasons[0]


def test_a_dirty_slot_still_counts_toward_the_limit(make: Callable[[Config | None], Pool], config: Config) -> None:
    pool = make(replace(config, max_slots=1))
    slot = pool.acquire("run-1", "main")
    (slot.path / "stray.txt").write_text("work", encoding="utf-8")
    with pytest.raises(DirtySlotError):
        slot.finish()
    with pytest.raises(NoFreeSlotError):
        pool.acquire("run-2", "main")
    assert len(pool.slots()) == 1


def test_an_exception_leaves_the_slot_dirty_and_free_of_its_lease(pool: Pool) -> None:
    message = "agent crashed"
    slot = pool.acquire("run-1", "main")

    def crash() -> None:
        with slot:
            (slot.path / "half.txt").write_text("half", encoding="utf-8")
            raise RuntimeError(message)

    with pytest.raises(RuntimeError):
        crash()
    assert _states(pool) == ["dirty"]
    assert (slot.path / "half.txt").exists()


def test_leaving_the_block_without_files_releases_a_clean_slot(pool: Pool) -> None:
    with pool.acquire("run-1", "main"):
        pass
    assert _states(pool) == ["ready"]


def test_leaving_the_block_with_files_raises_and_marks_dirty(pool: Pool) -> None:
    with pytest.raises(DirtySlotError), pool.acquire("run-1", "main") as slot:
        (slot.path / "stray.txt").write_text("work", encoding="utf-8")
    assert _states(pool) == ["dirty"]


def test_ignored_files_survive_a_finish_and_are_not_leftovers(pool: Pool) -> None:
    with pool.acquire("run-1", "main") as slot:
        (slot.path / ".venv" / "extra").write_text("cache", encoding="utf-8")
    with pool.acquire("run-2", "main") as slot:
        assert (slot.path / ".venv" / "extra").read_text(encoding="utf-8") == "cache"


def test_a_holder_that_dies_frees_the_lease_and_leaves_the_files(pool: Pool, repo: Path, env: Mapping[str, str]) -> None:
    code = (
        "import os, sys\n"
        "from pathlib import Path\n"
        "from any_slot import Check, Config, Pool\n"
        "class P:\n"
        "    inputs = ()\n"
        "    probe = True\n"
        "    def prepare(self, path): return Check(ok=True)\n"
        "    def ready(self, path): return Check(ok=True)\n"
        f"slot = Pool(Path({str(repo)!r}), P(), {dict(env)!r}, Config(min_free_gb=0.0)).acquire('doomed', 'main')\n"
        "(slot.path / 'half.txt').write_text('half', encoding='utf-8')\n"
        "print('held', flush=True)\n"
        "os._exit(0)\n"
    )
    out = subprocess.run((sys.executable, "-c", code), check=True, capture_output=True, text=True).stdout
    assert out.strip() == "held"
    (info,) = pool.slots()
    assert (info.state, info.files, info.owner) == ("dirty", ("half.txt",), "doomed")
    with pool.resume("doomed", "main") as back:
        assert (back.path / "half.txt").read_text(encoding="utf-8") == "half"
        (back.path / "half.txt").unlink()


def test_a_run_nobody_holds_work_for_cannot_be_resumed(pool: Pool) -> None:
    with pytest.raises(SlotReusedError):
        pool.resume("never-ran", "main")


def test_discard_needs_the_exact_list_of_files(pool: Pool) -> None:
    slot = pool.acquire("run-1", "main")
    (slot.path / "one.txt").write_text("1", encoding="utf-8")
    (slot.path / "two.txt").write_text("2", encoding="utf-8")
    with pytest.raises(DirtySlotError):
        slot.finish()
    with pytest.raises(NotConfirmedError):
        pool.discard("slot-1", confirm=["one.txt"])
    assert (slot.path / "two.txt").exists()
    pool.discard("slot-1", confirm=["two.txt", "one.txt"])
    assert _states(pool) == ["ready"]


def test_a_held_slot_cannot_be_discarded_saved_or_retired(pool: Pool) -> None:
    with pool.acquire("run-1", "main"):
        with pytest.raises(NoFreeSlotError):
            pool.discard("slot-1", confirm=[])
        with pytest.raises(NoFreeSlotError):
            pool.save("slot-1")
        with pytest.raises(NoFreeSlotError):
            pool.retire("slot-1", "because")


def test_a_pause_saves_the_work_and_settling_removes_it(pool: Pool) -> None:
    slot = pool.acquire("run-1", "main", ticket="T-1")
    (slot.path / "work.txt").write_text("half", encoding="utf-8")
    slot.finish(Save.PAUSE)
    assert _states(pool) == ["ready"]
    (saved,) = pool.saved()
    assert (saved.ticket, saved.run, saved.kind) == ("T-1", "run-1", "pause")
    pool.settled("run-1")
    assert pool.saved() == ()


def test_a_keep_saves_the_work_to_a_branch_and_survives_settling(pool: Pool, repo: Path, git: Callable[..., str]) -> None:
    slot = pool.acquire("run-1", "main", ticket="T-1")
    (slot.path / "work.txt").write_text("failed attempt", encoding="utf-8")
    slot.finish(Save.KEEP)
    pool.settled("run-1")
    (saved,) = pool.saved()
    assert saved.kind == "keep"
    assert git(repo, "show", "yose/parked/run-1:work.txt") == "failed attempt"
    assert git(repo, "log", "-1", "--format=%P", "yose/parked/run-1") == git(repo, "rev-parse", "main")


def test_five_tickets_with_unreviewed_kept_work_stop_new_tickets(make: Callable[[Config | None], Pool], config: Config) -> None:
    pool = make(replace(config, max_kept=2))
    for number in (1, 2):
        slot = pool.acquire(f"run-{number}", "main", ticket=f"T-{number}")
        (slot.path / "work.txt").write_text(str(number), encoding="utf-8")
        slot.finish(Save.KEEP)
    with pytest.raises(KeptLimitError) as caught:
        pool.acquire("run-3", "main", ticket="T-3")
    assert caught.value.tickets == ("T-1", "T-2")
    pool.acquire("run-4", "main", ticket="T-1").finish()
    pool.finish_ticket("T-1")
    pool.acquire("run-3", "main", ticket="T-3").finish()


def test_saved_work_is_only_removed_by_naming_it(pool: Pool) -> None:
    slot = pool.acquire("run-1", "main", ticket="T-1")
    (slot.path / "work.txt").write_text("x", encoding="utf-8")
    slot.finish(Save.KEEP)
    pool.finish_ticket("T-1")
    (saved,) = pool.saved()
    assert saved.finished
    pool.drop_saved(saved.ref)
    assert pool.saved() == ()
