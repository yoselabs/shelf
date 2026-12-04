"""Drain, crash and restart over a real file database. A crash is an entry whose owner no longer exists; a restart is a new connection."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

import pytest
from any_outbox import Entry, Observed, Outbox, State
from sqlite_store import Schema, Store

from any_drain import Boundary, Conclusion, Drain, Gate, GateClosedError, Phase, Result, Seen, Worker

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Callable
    from pathlib import Path

    from sqlite_store import StoreConnection


@dataclass
class World:
    """What the test's world says: owners alive, and what happened to each action key."""

    alive: set[str]
    happened: dict[str, Observed]
    asked: list[str]

    def observe(self, owner: str) -> Seen:
        return Seen.ALIVE if owner in self.alive else Seen.GONE

    def world(self, entry: Entry) -> Observed:
        self.asked.append(entry.key)
        return self.happened.get(entry.key, Observed.UNKNOWN)


@pytest.fixture
def world() -> World:
    return World(alive=set(), happened={}, asked=[])


@pytest.fixture
def drain(gate: Gate, outbox: Outbox, world: World) -> Drain:
    return Drain(gate, outbox, "reconciler", world.observe, world.world, wait=lambda _seconds: None)


def test_running_work_is_waited_for_and_new_work_is_refused_meanwhile(drain: Drain, outbox: Outbox, gate: Gate, world: World) -> None:
    outbox.record("a", "claim", "agent-1", {}, admit=gate.admit)
    world.alive.add("agent-1")
    reports: list[Result] = []
    refused: list[bool] = []

    def wait(_seconds: float) -> None:
        with pytest.raises(GateClosedError):
            outbox.record("b", "claim", "agent-2", {}, admit=gate.admit)
        refused.append(True)
        world.alive.discard("agent-1")
        entry = outbox.get("a")
        assert entry is not None
        outbox.finish(entry)

    watching = Drain(gate, outbox, "reconciler", world.observe, world.world, wait=wait, report=reports.append)
    found = watching.drain()
    assert found.conclusion is Conclusion.COMPLETE and refused == [True]
    assert [(r.conclusion, [w.subject for w in r.active]) for r in reports] == [
        (Conclusion.WAITING, []),
        (Conclusion.WAITING, ["a"]),
    ]
    assert gate.boundary() == Boundary(1, Phase.COMPLETE) and gate.drained()


def test_work_that_is_not_an_outbox_entry_also_blocks_completion(drain: Drain, world: World) -> None:
    world.alive.add("child")
    running = [Worker("child", "child")]

    def wait(_seconds: float) -> None:
        world.alive.clear()

    found = replace(drain, owners=lambda: running, wait=wait).drain()
    assert found.conclusion is Conclusion.COMPLETE


def test_a_crashed_owners_entry_is_reconciled_by_the_restarted_process(connections: Callable[[], StoreConnection], world: World) -> None:
    before_crash = Outbox(connections(), "action")
    before_crash.record("push", "land", "dead-1", {"ref": "main"})
    before_crash.record("claim", "claim", "dead-1", {"task": "t"})
    world.happened = {"push": Observed.HAPPENED, "claim": Observed.ABSENT}

    restarted = Outbox(connections(), "action")  # a fresh process, a fresh connection
    seen_in_transaction: list[bool] = []

    def ask(entry: Entry) -> Observed:
        with restarted.db.read() as con:
            seen_in_transaction.append(con.in_transaction)
        return world.world(entry)

    found = Drain(Gate(restarted), restarted, "restarted", world.observe, ask, wait=lambda _s: None).drain()
    assert found.conclusion is Conclusion.COMPLETE and found.unresolved == ()
    assert seen_in_transaction == [False, False]
    assert {key: (restarted.get(key) or pytest.fail(key)).state for key in ("push", "claim")} == {
        "push": State.DONE,
        "claim": State.RELEASED,
    }
    assert Gate(restarted).drained()


def test_an_action_the_world_cannot_place_keeps_the_fence_and_blocks_new_work(drain: Drain, outbox: Outbox, gate: Gate) -> None:
    outbox.record("push", "land", "dead", {})
    found = drain.drain()
    assert found.conclusion is Conclusion.UNAVAILABLE
    assert [w.subject for w in found.uncertain] == ["push"] and found.unresolved[0].state is State.UNCERTAIN
    assert gate.boundary() == Boundary(1, Phase.DRAINING)
    with pytest.raises(GateClosedError):
        outbox.record("more", "claim", "me", {}, admit=gate.admit)


def test_an_owner_that_cannot_be_observed_is_never_treated_as_gone(drain: Drain, outbox: Outbox, gate: Gate) -> None:
    outbox.record("a", "claim", "who", {})
    found = replace(drain, observe=lambda _owner: Seen.UNKNOWN).drain()
    assert found.conclusion is Conclusion.UNAVAILABLE and gate.boundary().phase is Phase.DRAINING
    entry = outbox.get("a")
    assert entry is not None and entry.state is State.PENDING  # nothing was reconciled


def test_a_competing_reconciler_leaves_the_entry_unresolved_and_asks_nothing(drain: Drain, outbox: Outbox, world: World) -> None:
    outbox.record("a", "claim", "dead", {})
    raced: list[Entry] = []

    def observe(owner: str) -> Seen:
        if not raced:  # another reconciler adopts between our snapshot and our own adoption
            stale = outbox.get("a")
            assert stale is not None
            raced.append(stale)
            assert outbox.adopt(stale, "other") is not None
        return world.observe(owner)

    found = replace(drain, observe=observe).inspect(1)
    assert world.asked == []
    assert found.conclusion is Conclusion.UNAVAILABLE and [e.key for e in found.unresolved] == ["a"]
    entry = outbox.get("a")
    assert entry is not None and (entry.owner, entry.state) == ("other", State.PENDING)


def test_an_interrupted_wait_leaves_the_fence_and_a_restart_joins_the_same_request(
    connections: Callable[[], StoreConnection], world: World
) -> None:
    first = Outbox(connections(), "action")
    first.record("a", "claim", "agent", {})
    world.alive.add("agent")

    def interrupted(_seconds: float) -> None:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        Drain(Gate(first), first, "r1", world.observe, world.world, wait=interrupted).drain()
    assert Gate(first).boundary() == Boundary(1, Phase.DRAINING)

    world.alive.clear()  # the agent died while nobody was waiting; the world says it never happened
    second = Outbox(connections(), "action")
    world.happened["a"] = Observed.ABSENT
    resumed = Drain(Gate(second), second, "r2", world.observe, world.world, wait=lambda _s: None).drain()
    assert (resumed.conclusion, resumed.generation) == (Conclusion.COMPLETE, 1)


def test_restart_finishes_a_draining_boundary_and_only_a_later_call_reopens(drain: Drain, outbox: Outbox, gate: Gate) -> None:
    gate.request()
    finished = drain.restart()
    assert isinstance(finished, Result) and finished.conclusion is Conclusion.COMPLETE
    assert gate.boundary() == Boundary(1, Phase.COMPLETE)
    assert drain.restart() == Boundary(2, Phase.OPEN)
    assert drain.restart() == Boundary(2, Phase.OPEN)  # already open: nothing changes
    with pytest.raises(GateClosedError):
        outbox.record("old", "claim", "scheduler", {}, admit=gate.admit_at(0))
    outbox.record("new", "claim", "scheduler", {}, admit=gate.admit_at(2))


def test_restart_rechecks_idle_and_refuses_an_unknown_owner(drain: Drain, gate: Gate, outbox: Outbox) -> None:
    gate.request()
    assert drain.drain().conclusion is Conclusion.COMPLETE
    entry = outbox.record("late", "claim", "ghost", {})  # work appeared behind a completed boundary
    result = replace(drain, observe=lambda _owner: Seen.UNKNOWN).restart()
    assert isinstance(result, Result) and result.conclusion is Conclusion.UNAVAILABLE
    assert gate.boundary().phase is Phase.COMPLETE and entry.state is State.PENDING


def test_a_boundary_that_moves_during_the_scan_is_refused_not_completed(drain: Drain, gate: Gate) -> None:
    moved: list[Boundary | None] = []

    def owners() -> tuple[Worker, ...]:
        if not moved:  # another process completes and reopens this boundary mid-scan
            assert gate.complete(1)
            moved.append(gate.reopen(Boundary(1, Phase.COMPLETE)))
        return ()

    gate.request()
    found = replace(drain, owners=owners).drain()
    assert (found.conclusion, found.generation) == (Conclusion.REFUSED, 1)
    assert moved == [Boundary(2, Phase.OPEN)]


def test_settle_reconciles_only_dead_owners_of_the_named_kinds_and_requests_no_drain(
    drain: Drain, outbox: Outbox, gate: Gate, world: World
) -> None:
    outbox.record("dead-claim", "claim", "dead", {})
    outbox.record("live-claim", "claim", "live", {})
    outbox.record("dead-land", "land", "dead", {})
    world.alive.add("live")
    world.happened["dead-claim"] = Observed.ABSENT
    found = drain.settle({"claim"})
    assert world.asked == ["dead-claim"]
    assert [entry.key for entry in found.unresolved] == ["live-claim"] and found.conclusion is Conclusion.WAITING
    assert gate.boundary() == Boundary(0, Phase.OPEN)
    assert {e.key for e in outbox.pending()} == {"live-claim", "dead-land"}


def test_a_schema_changing_upgrade_waits_for_the_drained_state(
    connections: Callable[[], StoreConnection], schema: Schema, path: Path, world: World
) -> None:
    outbox = Outbox(connections(), "action")
    gate = Gate(outbox)
    outbox.record("a", "claim", "agent", {})
    world.alive.add("agent")
    assert not gate.drained()
    gate.request()
    assert not gate.drained()
    world.alive.clear()
    world.happened["a"] = Observed.ABSENT
    assert Drain(gate, outbox, "r", world.observe, world.world, wait=lambda _s: None).drain().conclusion is Conclusion.COMPLETE
    assert gate.drained()

    def add_note(con: sqlite3.Connection) -> None:
        con.execute("ALTER TABLE action ADD COLUMN note TEXT")

    upgraded = Schema(version=2, ddl=schema.ddl, steps={1: add_note}, name="drain test", revisioned=schema.revisioned)
    con = Store(upgraded).open_rw(path)
    assert con is not None
    try:
        assert con.execute("PRAGMA user_version").fetchone() == (2,)
    finally:
        con.close()
