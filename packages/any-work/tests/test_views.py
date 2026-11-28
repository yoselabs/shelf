"""The live view: one key, a status-page list, progress per kind; claimed is read from the flock, never stored."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlite_store import Schema, Store

from any_work import Cancelled, Failure, Item, Kind, State, Status, Work

if TYPE_CHECKING:
    from pathlib import Path

    from any_work.testing import ManualClock


def test_state_of_an_unknown_key_is_none(work: Work) -> None:
    assert work.state("nope") is None


def test_each_state_is_reported_and_claimed_exists_only_while_held(work: Work) -> None:
    work.add([Item(k) for k in ("p", "c", "d", "perm", "q", "x")])
    held = []
    for _ in range(6):
        c = work.claim()
        assert c is not None
        held.append(c)
    by_key = {c.key: c for c in held}
    by_key["d"].finish()
    by_key["perm"].finish(Failure(Kind.PERMANENT, "no"))
    by_key["x"].release()
    assert work.cancel_key("x") == Cancelled("x")
    by_key["p"].release()
    states = {r.key: r.state for r in work.rows()}
    assert states["d"] is State.DONE
    assert states["perm"] is State.PERMANENT
    assert states["x"] is State.CANCELLED
    assert states["c"] is State.CLAIMED
    assert states["q"] is State.CLAIMED
    assert states["p"] is State.PENDING
    by_key["c"].release()
    by_key["q"].release()
    row = work.state("c")
    assert row is not None
    assert row.state is State.PENDING


def test_rows_are_ordered_by_priority_then_insertion_and_carry_attempts_and_error(work: Work, clock: ManualClock) -> None:
    work.add([Item("b", priority=1), Item("a", priority=0), Item("c", priority=1), Item("d", kind="other", priority=0)])
    c = work.claim()
    assert c is not None
    assert c.key == "a"
    c.finish(Failure(Kind.TRANSIENT, "429"))
    clock.now += 10_000
    assert [r.key for r in work.rows()] == ["a", "d", "b", "c"]
    assert [r.key for r in work.rows("other")] == ["d"]
    assert [r.key for r in work.rows(limit=2)] == ["a", "d"]
    first = work.rows()[0]
    assert (first.attempts, first.last_error, first.state) == (1, "429", State.PENDING)


def test_progress_has_a_cancelled_count_per_kind(work: Work) -> None:
    work.add([Item("a", kind="render"), Item("b", kind="render")])
    assert work.cancel_key("a") == Cancelled("a")
    p = work.progress()
    assert p.by_kind["render"][Status.CANCELLED] == 1
    assert p.by_kind["render"][Status.PENDING] == 1


def test_a_v1_table_is_upgraded_in_place_keeping_every_row(tmp_path: Path) -> None:
    v1 = Schema(
        version=1,
        name="any-work",
        ddl="""
            CREATE TABLE work (key TEXT PRIMARY KEY, kind TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('pending', 'done', 'permanent', 'quarantined')),
                attempts INTEGER NOT NULL DEFAULT 0, last_error TEXT, fp TEXT, next_try_at REAL NOT NULL,
                priority INTEGER NOT NULL DEFAULT 0, payload TEXT NOT NULL);
            CREATE INDEX work_due ON work (status, priority, next_try_at)
        """,
        steps={},
    )
    con = Store(v1).open_rw(tmp_path / "w.db")
    assert con is not None
    con.execute("INSERT INTO work VALUES ('a', 'k', 'done', 2, 'e', 'f', 5.0, 1, '{}')")
    con.execute("INSERT INTO work VALUES ('b', 'k', 'pending', 0, NULL, NULL, 5.0, 0, '{}')")
    con.close()
    work = Work(tmp_path / "w.db", tmp_path / "l")
    assert {r.key: (r.state, r.attempts) for r in work.rows()} == {"a": (State.DONE, 2), "b": (State.PENDING, 0)}
    assert work.cancel_key("b") == Cancelled("b")
    work.close()
