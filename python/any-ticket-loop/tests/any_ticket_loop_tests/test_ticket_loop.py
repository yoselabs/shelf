from __future__ import annotations

import json
from typing import TYPE_CHECKING

from any_ticket_loop import Done, Failed, Gone, JsonStore, MemoryStore, Quota, Row, Running, State
from any_ticket_loop.testing import FakeLanding

if TYPE_CHECKING:
    from pathlib import Path

    from .rig import Rig


def keys(rows: tuple[Row, ...]) -> list[str]:
    return [r.key.split("/")[1] for r in rows]


def test_never_more_runs_than_slots_and_the_next_task_starts_when_one_ends(rig: Rig) -> None:
    rig.tree({"a": (), "b": (), "c": ()})
    rig.runner.script("f:1/b", Running())
    loop = rig.loop(slots=2)
    assert loop.tick().started == ("f:1/a", "f:1/b")
    assert keys(loop.status().rows) == ["a", "b"]
    assert loop.status().free == 0
    second = loop.tick()
    assert second.closed == ("f:1/a",)
    assert second.started == ("f:1/c",)
    assert len(loop.status().rows) <= 2


def test_a_task_never_starts_before_what_it_needs_is_closed(rig: Rig) -> None:
    rig.tree({"a": (), "b": ("a",), "c": ("a",), "d": ("b", "c")})
    loop = rig.loop(slots=4)
    order: list[str] = []
    for _ in range(6):
        order += list(loop.tick().started)
    assert order == ["f:1/a", "f:1/b", "f:1/c", "f:1/d"]
    assert rig.board().finished


def test_a_new_loop_over_the_same_state_adopts_a_live_run_and_does_not_start_it_twice(rig: Rig) -> None:
    rig.tree({"a": ()})
    rig.runner.script("f:1/a", Running(), Done("a"))
    assert rig.loop().tick().started == ("f:1/a",)
    reborn = rig.loop()
    assert reborn.tick().started == ()
    assert [launch for launch, _ in rig.runner.launches] == ["f:1/a#1"]
    assert reborn.tick().closed == ("f:1/a",)


def test_a_kill_between_the_claim_and_the_launch_launches_once(rig: Rig) -> None:
    rig.tree({"a": ()})
    [a] = rig.kids()
    rig.dispatch.claim(a, "me")
    rig.store.write(State({a.key: Row(a.key, a.id, "launching")}))
    loop = rig.loop()
    assert loop.tick().started == ("f:1/a",)
    assert loop.tick().closed == ("f:1/a",)
    assert rig.runner.launches == [("f:1/a#1", False)]


def test_a_kill_before_the_claim_claims_once_and_a_task_taken_meanwhile_is_forgotten(rig: Rig) -> None:
    rig.tree({"a": (), "b": ()})
    a, b = rig.kids()
    rig.store.write(State({a.key: Row(a.key, a.id, "claiming"), b.key: Row(b.key, b.id, "claiming")}))
    rig.dispatch.claim(b, "someone else")
    loop = rig.loop()
    assert loop.tick().started == ("f:1/a",)
    assert loop.tick().closed == ("f:1/a",)
    assert rig.store.read().rows == {}
    assert rig.runner.launches == [("f:1/a#1", False)]


def test_a_lost_state_file_still_picks_up_a_task_whose_lease_lapsed(rig: Rig) -> None:
    rig.tree({"a": ()})
    [a] = rig.kids()
    rig.dispatch.claim(a, "me")
    rig.dispatch.expire(a.id)
    assert rig.loop().tick().started == ("f:1/a",)


def test_a_run_that_vanished_is_launched_again_once_then_parked(rig: Rig) -> None:
    rig.tree({"a": ()})
    rig.runner.script("f:1/a", Running())
    loop = rig.loop(max_attempts=2)
    loop.tick()
    rig.runner.vanish("f:1/a#1")
    again = loop.tick()
    assert [launch for launch, _ in rig.runner.launches] == ["f:1/a#1", "f:1/a#2"]
    assert again.parked == ()
    rig.runner.vanish("f:1/a#2")
    final = loop.tick()
    assert final.parked == ("f:1/a",)
    assert [h.parked for h in rig.kids()] == ["the run vanished"]
    assert rig.store.read().rows == {}


def test_a_quota_wait_keeps_its_slot_blocks_new_work_and_resumes_the_same_run_at_its_time(rig: Rig) -> None:
    rig.tree({"a": (), "b": ()})
    rig.runner.script("f:1/a", Quota(until=100.0, reason="five-hour limit"), Done("a"))
    loop = rig.loop(slots=2)
    first = loop.tick()
    assert first.started == ("f:1/a", "f:1/b")
    rig.runner.script("f:1/b", Running())
    assert loop.tick().waiting == ("f:1/a",)
    rig.clock[0] = 50.0
    assert loop.tick().started == ()
    rig.clock[0] = 100.0
    woken = loop.tick()
    assert ("f:1/a#1", True) in rig.runner.launches
    assert woken.started == ()
    assert loop.tick().closed == ("f:1/a",)


def test_a_waiting_run_blocks_taking_new_work_even_with_a_free_slot(rig: Rig) -> None:
    rig.tree({"a": (), "b": ()})
    rig.runner.script("f:1/a", Quota(until=100.0))
    rig.runner.script("f:1/b", Done("b"))
    loop = rig.loop(slots=2)
    loop.tick()
    loop.tick()
    assert keys(loop.status().rows) == ["a"]
    assert loop.status().free == 1
    assert loop.tick().started == ()


def test_too_many_quota_wakes_park_the_task(rig: Rig) -> None:
    rig.tree({"a": ()})
    rig.runner.script("f:1/a", Quota(until=10.0))
    loop = rig.loop(max_wakes=1)
    loop.tick()
    loop.tick()
    rig.clock[0] = 10.0
    parked: tuple[str, ...] = ()
    for _ in range(5):
        parked += loop.tick().parked
    assert parked == ("f:1/a",)


def test_a_failure_parks_only_what_depends_on_it_and_siblings_go_on(rig: Rig) -> None:
    rig.tree({"a": (), "b": ("a",), "c": ()})
    rig.runner.script("f:1/a", Failed("tests red", retry=False))
    loop = rig.loop(slots=3)
    for _ in range(3):
        loop.tick()
    state = rig.board()
    assert [h.key for h in state.parked] == ["f:1/a"]
    assert [h.key for h in state.stuck] == ["f:1/b"]
    assert [h.key for h in state.done] == ["f:1/c"]
    assert state.stalled
    assert [h.parked for h in state.parked] == ["tests red"]


def test_a_retryable_failure_runs_again_under_a_new_run_id_before_parking(rig: Rig) -> None:
    rig.tree({"a": ()})
    rig.runner.script("f:1/a", Failed("flaky"))
    loop = rig.loop(max_attempts=2)
    loop.tick()
    loop.tick()
    assert rig.runner.launches == [("f:1/a#1", False), ("f:1/a#2", False)]
    assert loop.tick().parked == ("f:1/a",)


def test_after_enough_parks_in_a_row_the_loop_stops_taking_tickets_and_says_so(rig: Rig) -> None:
    rig.tree({"a": (), "b": (), "c": ()})
    for key in ("a", "b", "c"):
        rig.runner.script(f"f:1/{key}", Failed("red", retry=False))
    loop = rig.loop(slots=1, stop_after=2)
    for _ in range(4):
        loop.tick()
    assert loop.status().halted
    assert [h.key for h in rig.board().claimable] == ["f:1/c"]


def test_a_success_resets_the_run_of_parks(rig: Rig) -> None:
    rig.tree({"a": (), "b": (), "c": ()})
    rig.runner.script("f:1/a", Failed("red", retry=False))
    rig.runner.script("f:1/c", Failed("red", retry=False))
    loop = rig.loop(slots=1, stop_after=2)
    for _ in range(4):
        loop.tick()
    assert not loop.status().halted
    assert loop.status().streak == 1


def test_a_landing_that_refuses_parks_the_task_with_its_reason_and_one_that_accepts_closes_it(rig: Rig) -> None:
    rig.tree({"a": (), "b": ()})
    landing = FakeLanding({"f:1/a": "merge conflict"})
    loop = rig.loop(landing=landing)
    loop.tick()
    report = loop.tick()
    assert (report.closed, report.parked) == (("f:1/b",), ("f:1/a",))
    assert [h.parked for h in rig.board().parked] == ["merge conflict"]
    assert sorted(landing.asked) == [("f:1/a", "f:1/a#1"), ("f:1/b", "f:1/b#1")]


def test_a_close_replayed_after_the_task_is_already_closed_is_not_a_failure(rig: Rig) -> None:
    rig.tree({"a": ()})
    [a] = rig.kids()
    rig.dispatch.close_claimed(rig.dispatch.claim(a, "me"), "merged")
    rig.store.write(State({a.key: Row(a.key, a.id, "closing", note="merged")}))
    report = rig.loop().tick()
    assert (report.closed, report.errors, rig.store.read().rows) == (("f:1/a",), (), {})


def test_a_claim_taken_by_someone_else_stops_the_run_and_forgets_it(rig: Rig) -> None:
    rig.tree({"a": ()})
    rig.runner.script("f:1/a", Running())
    loop = rig.loop()
    loop.tick()
    [a] = rig.kids()
    rig.dispatch.expire(a.id)
    rig.dispatch.claim(a, "someone else")
    report = loop.tick()
    assert report.lost == ("f:1/a",)
    assert rig.runner.stopped == ["f:1/a#1"]
    assert rig.store.read().rows == {}


def test_an_unreadable_tracker_changes_nothing_and_is_reported(rig: Rig) -> None:
    rig.tree({"a": ()})
    rig.runner.script("f:1/a", Running())
    loop = rig.loop()
    loop.tick()
    before = rig.store.read()
    rig.dispatch.down = True
    report = loop.tick()
    assert report.errors
    assert rig.store.read() == before
    rig.dispatch.down = False
    assert loop.tick().errors == ()


def test_stop_all_gives_every_task_back_ready_again(rig: Rig) -> None:
    rig.tree({"a": (), "b": ()})
    rig.runner.script("f:1/a", Running())
    rig.runner.script("f:1/b", Running())
    loop = rig.loop()
    loop.tick()
    assert loop.stop_all().lost == ("f:1/a", "f:1/b")
    assert rig.runner.live() == []
    assert [h.key for h in rig.board().claimable] == ["f:1/a", "f:1/b"]
    assert rig.store.read().rows == {}


def test_a_draining_loop_finishes_what_runs_and_takes_nothing_new(rig: Rig) -> None:
    rig.tree({"a": (), "b": ()})
    rig.runner.script("f:1/a", Running(), Done("a"))
    loop = rig.loop(slots=1)
    loop.tick()
    loop.drain()
    loop.tick()
    report = loop.tick()
    assert (report.closed, report.started) == (("f:1/a",), ())


def test_the_order_is_the_task_key_so_a_replay_picks_the_same_task(rig: Rig) -> None:
    rig.tree({"z": (), "m": (), "a": ()})
    rig.runner.script("f:1/a", Running())
    rig.runner.script("f:1/m", Running())
    rig.runner.script("f:1/z", Running())
    assert rig.loop(slots=2).tick().started == ("f:1/a", "f:1/m")


def test_the_json_store_round_trips_and_a_missing_file_is_an_empty_state(tmp_path: Path) -> None:
    store = JsonStore(tmp_path / "deep" / "loop.json")
    assert store.read() == State()
    state = State({"k": Row("k", "id-1", "waiting", attempt=2, wakes=1, wake_at=5.5, note="why")}, streak=2)
    store.write(state)
    assert store.read() == state
    assert json.loads((tmp_path / "deep" / "loop.json").read_text())["streak"] == 2
    assert MemoryStore().read() == State()


def test_a_gone_outcome_reads_as_a_retryable_failure_with_its_reason(rig: Rig) -> None:
    rig.tree({"a": ()})
    rig.runner.script("f:1/a", Gone("host rebooted"))
    loop = rig.loop(max_attempts=1)
    loop.tick()
    assert loop.tick().parked == ("f:1/a",)
    assert [h.parked for h in rig.board().parked] == ["host rebooted"]


def test_the_tracker_order_decides_what_runs_first_not_the_task_key(rig: Rig) -> None:
    rig.tree({"a": (), "z": ()})
    by_priority = [h for h in rig.kids() if h.key == "f:1/z"] + [h for h in rig.kids() if h.key == "f:1/a"]
    rig.dispatch.ready = lambda _label: by_priority
    assert rig.loop(slots=1).tick().started == ("f:1/z",)
