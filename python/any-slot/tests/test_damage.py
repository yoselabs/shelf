from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from any_slot import Config, NoFreeSlotError, Pool, Save, StateDamagedError
from any_slot.writers import Writers

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from any_slot.fakes import Script


def _one_slot(make: Callable[[Config | None], Pool], config: Config) -> Pool:
    pool = make(replace(config, max_slots=1))
    pool.acquire("run-0", "main").finish()
    return pool


def _state(pool: Pool) -> str:
    (info,) = pool.slots()
    return info.state


@pytest.mark.parametrize(
    ("suffix", "garbage"),
    [(".evidence", "[1, 2]"), (".writers", "not a row")],
)
def test_a_damaged_slot_record_keeps_the_slot_dirty_and_never_hands_it_out(
    make: Callable[[Config | None], Pool], config: Config, repo: Path, suffix: str, garbage: str
) -> None:
    pool = _one_slot(make, config)
    folder = repo / ".yose" / ("state/evidence" if suffix == ".evidence" else "slots")
    (folder / f"slot-1{suffix}").write_text(garbage, encoding="utf-8")
    (info,) = pool.slots()
    assert info.state == "dirty"
    assert "damaged" in info.why
    with pytest.raises(NoFreeSlotError) as refused:
        pool.acquire("run-1", "main")
    assert "waits for a person" in refused.value.reasons[0]


def test_a_damaged_writers_file_is_refused_by_the_registry_itself(tmp_path: Path) -> None:
    slot = tmp_path / "slot-1"
    slot.mkdir()
    (tmp_path / "slot-1.writers").write_text("12 boot\n", encoding="utf-8")
    with pytest.raises(StateDamagedError):
        Writers().holders(slot)


def test_a_damaged_breaker_record_stops_replacing_slots(
    make: Callable[[Config | None], Pool], config: Config, repo: Path, script: Script
) -> None:
    pool = _one_slot(make, config)
    (repo / ".yose" / "state" / "breaker.json").write_text("nope", encoding="utf-8")
    script.ready_fails.extend(["unknown", "unknown"])
    with pytest.raises(StateDamagedError):
        pool.acquire("run-1", "main")


def test_a_damaged_finished_list_stops_new_tickets(make: Callable[[Config | None], Pool], repo: Path) -> None:
    pool = make(None)
    slot = pool.acquire("run-1", "main", ticket="T-1")
    (slot.path / "w.txt").write_text("x", encoding="utf-8")
    slot.finish(Save.KEEP)
    (repo / ".yose" / "state").mkdir(exist_ok=True)
    (repo / ".yose" / "state" / "finished.json").write_text("{", encoding="utf-8")
    with pytest.raises(StateDamagedError):
        pool.acquire("run-2", "main", ticket="T-2")


def test_a_damaged_probe_verdict_is_refused(make: Callable[[Config | None], Pool], repo: Path, git: Callable[..., str]) -> None:
    pool = make(None)
    commit = git(repo, "rev-parse", "main")
    (repo / ".yose" / "state" / "probe").mkdir(parents=True)
    (repo / ".yose" / "state" / "probe" / f"{commit}.json").write_text("garbage", encoding="utf-8")
    with pytest.raises(StateDamagedError):
        pool.probe("main")


def test_a_saved_ref_with_a_mangled_message_is_refused(make: Callable[[Config | None], Pool], repo: Path, git: Callable[..., str]) -> None:
    pool = make(None)
    tree = git(repo, "rev-parse", "main^{tree}")
    commit = git(repo, "commit-tree", tree, "-m", "no trailers")
    git(repo, "update-ref", "refs/yose/saved/T-1/run-1/1", commit)
    with pytest.raises(StateDamagedError):
        pool.saved()
    with pytest.raises(StateDamagedError):
        pool.acquire("run-2", "main", ticket="T-2")
