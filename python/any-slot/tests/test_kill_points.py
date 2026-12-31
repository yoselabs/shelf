from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from any_slot import Config, Pool, Save

if TYPE_CHECKING:
    from collections.abc import Callable

BOOM = "killed here"
SOURCE_STATES = {"unprepared", "ready", "dirty", "acquired", "broken"}


class KilledError(Exception):
    pass


def _killer(target: str) -> Callable[[str], None]:
    def point(name: str) -> None:
        if name == target:
            raise KilledError(BOOM)

    return point


def _after(pool: Pool) -> None:
    assert {info.state for info in pool.slots()} <= SOURCE_STATES
    with pool.acquire("later", "main") as slot:
        assert (slot.path / "a.txt").exists()


@pytest.mark.parametrize("point", ["create.worktree", "create.prepared"])
def test_a_kill_while_creating_leaves_a_slot_the_next_acquire_can_use(
    make: Callable[[Config | None], Pool], config: Config, point: str
) -> None:
    pool = make(replace(config, point=_killer(point)))
    with pytest.raises(KilledError):
        pool.create(1)
    again = make(config)
    again.reconcile()
    _after(again)


@pytest.mark.parametrize("point", ["acquire.claimed", "acquire.moved", "acquire.verified"])
def test_a_kill_while_acquiring_frees_the_slot_for_the_next_run(make: Callable[[Config | None], Pool], config: Config, point: str) -> None:
    make(None).acquire("seed", "main").finish()
    pool = make(replace(config, point=_killer(point)))
    with pytest.raises(KilledError):
        pool.acquire("run-1", "main")
    _after(make(config))


@pytest.mark.parametrize("point", ["finish.saved", "finish.cleaned"])
def test_a_kill_while_finishing_never_loses_the_work(make: Callable[[Config | None], Pool], config: Config, point: str) -> None:
    pool = make(replace(config, point=_killer(point)))
    slot = pool.acquire("run-1", "main", ticket="T-1")
    (slot.path / "work.txt").write_text("precious", encoding="utf-8")
    with pytest.raises(KilledError):
        slot.finish(Save.PAUSE)
    safe = make(config)
    saved = safe.saved()
    in_slot = (slot.path / "work.txt").exists()
    assert in_slot or saved
    if in_slot:
        assert {info.state for info in safe.slots()} <= {"dirty", "ready"}
    if saved:
        assert saved[0].run == "run-1"


@pytest.mark.parametrize("point", ["resume.restored"])
def test_a_kill_while_restoring_leaves_the_saved_work_where_it_was(
    make: Callable[[Config | None], Pool], config: Config, point: str
) -> None:
    pool = make(None)
    slot = pool.acquire("run-1", "main", ticket="T-1")
    (slot.path / "work.txt").write_text("precious", encoding="utf-8")
    slot.finish(Save.PAUSE)
    broken = make(replace(config, point=_killer(point)))
    with pytest.raises(KilledError):
        broken.resume("run-1", "main")
    assert len(make(config).saved()) == 1


def test_a_kill_while_retiring_still_leaves_a_usable_pool(make: Callable[[Config | None], Pool], config: Config) -> None:
    pool = make(replace(config, point=_killer("retire.moved")))
    pool.acquire("run-1", "main").finish()
    with pytest.raises(KilledError):
        pool.retire("slot-1", "damaged")
    _after(make(config))
