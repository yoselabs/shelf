from __future__ import annotations

from typing import TYPE_CHECKING, override

import pytest

from any_land.journal import FeatureLog
from any_land.model import CheckJob, CheckResult
from any_land.testing import World, read

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from any_land.model import Event


class FailsOnce:
    def __init__(self) -> None:
        self.runs = 0

    def run(self, job: CheckJob, /) -> CheckResult:
        self.runs += 1
        return CheckResult(ok=self.runs > 1, report="boom")


def test_a_failure_that_names_no_tests_is_rerun_once_before_anyone_is_blamed(world: World) -> None:
    world.integrator.open_feature("F")
    world.integrator.work.checks = FailsOnce()
    world.submit("F", "T1", world.task("T1", {"a.txt": "a\n"}))
    world.integrator.step(2000.0)
    assert world.integrator.status("F").merged == ("T1",)
    assert "flaky" in world.kinds("F")


def no_failures(_path: Path) -> tuple[str, ...]:
    return ()


def test_a_red_tip_is_not_retried_until_something_new_is_submitted(world: World) -> None:
    world.integrator.open_feature("F")
    world.submit("F", "T1", world.task("T1", {"a.txt": "a\n"}))
    world.integrator.step(2000.0)

    def red_now(path: Path) -> tuple[str, ...]:
        return ("t_all",) if read(path, "a.txt") else ()

    world.checks.rules["quick"] = red_now
    world.submit("F", "T2", world.task("T2", {"b.txt": "b\n"}))
    world.integrator.step(2100.0)
    assert "tip_red" in world.kinds("F")
    spent = world.checks.count("quick")
    world.integrator.step(2200.0)
    world.integrator.step(2300.0)
    assert world.checks.count("quick") == spent
    assert world.integrator.status("F").queue == ("T2",)
    world.checks.rules["quick"] = no_failures
    world.submit("F", "T3", world.task("T3", {"c.txt": "c\n"}))
    world.integrator.step(2400.0)
    assert set(world.integrator.status("F").merged) == {"T1", "T2", "T3"}


def test_a_commit_that_deletes_what_another_changed_is_a_conflict_with_a_candidate(world: World) -> None:
    world.integrator.open_feature("F")
    world.submit("F", "T1", world.task("T1", {"app.txt": "changed\n"}))
    world.integrator.step(2000.0)
    work = world.root / "task" / "T2"
    world.git("worktree", "add", "-q", "--detach", str(work), "main")
    world.source.run(work, "rm", "-q", "app.txt")
    world.source.run(work, "commit", "-q", "-m", "delete")
    sha = world.source.run(work, "rev-parse", "HEAD").out.strip()
    world.submit("F", "T2", sha)
    world.integrator.step(2100.0)
    assert any(e.kind == "conflict" and e.data["task"] == "T2" for e in world.integrator.events("F"))
    assert world.integrator.candidate("F", "T2") is not None


class KilledError(Exception):
    pass


class KillsAfterMove(FeatureLog):
    @override
    def append(self, feature: str, kind: str, at: float, data: Mapping[str, object]) -> Event:
        if kind == "merged":
            raise KilledError
        return super().append(feature, kind, at, data)


def test_a_kill_between_moving_the_branch_and_writing_the_event_does_not_merge_twice(world: World) -> None:
    world.integrator.open_feature("F")
    world.submit("F", "T1", world.task("T1", {"a.txt": "a\n"}))
    honest = world.integrator.work.journal
    world.integrator.work.journal = KillsAfterMove(world.integrator.root)
    with pytest.raises(KilledError):
        world.integrator.step(2000.0)
    world.integrator.work.journal = honest
    moved = world.tip("F")
    world.integrator.step(2100.0)
    assert world.tip("F") == moved
    assert world.integrator.status("F").merged == ("T1",)
    assert world.integrator.status("F").queue == ()


def test_a_revert_that_cannot_apply_cleanly_stops_and_leaves_the_branch_as_it_was(world: World) -> None:
    world.integrator.open_feature("F")
    first = world.task("T1", {"a.txt": "one\ntwo\nthree\n"})
    world.submit("F", "T1", first)
    second = world.task("T2", {"a.txt": "one\nTWO\nthree\n"}, base=first)
    world.submit("F", "T2", second)
    world.integrator.step(2000.0)
    tip = world.tip("F")
    assert world.integrator.status("F").merged == ("T1", "T2")
    events = world.integrator.revert("F", "T1")
    assert [event.kind for event in events] == ["revert_failed"]
    assert world.tip("F") == tip
    assert world.integrator.status("F").merged == ("T1", "T2")
    assert world.show(tip, "a.txt") == "one\nTWO\nthree\n"
    assert not (world.integrator.root / "wt" / "F").exists()
    again = world.integrator.revert("F", "T2")
    assert [event.kind for event in again] == ["reverted"]
    assert world.show(world.tip("F"), "a.txt") == "one\ntwo\nthree\n"
