"""Intent, action and result as three separate steps; the entry is durable before the action runs."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from sqlite_store import StoreConnection, StoreUnavailable

from any_outbox import Entry, IntentExistsError, InTransactionError, Outbox, State, outbox_ddl

if TYPE_CHECKING:
    import sqlite3
    from pathlib import Path

    from sqlite_store import Schema, Store


def test_the_intent_is_committed_before_the_action_runs(outbox: Outbox, store: Store, path: Path) -> None:
    seen: list[Entry | None] = []
    with outbox.action("k1", "push", "me", {"ref": "main"}) as call:
        seen.append(Outbox(store.connection(path), "action").get("k1"))  # a second reader sees the intent already
        call.finish({"sha": "abc"})
    assert seen[0] is not None
    assert seen[0].state is State.PENDING
    assert seen[0].payload == {"ref": "main"}
    done = outbox.get("k1")
    assert done is not None
    assert (done.state, done.result) == (State.DONE, {"sha": "abc"})
    assert outbox.pending() == ()


def test_a_body_that_says_nothing_finishes(outbox: Outbox) -> None:
    with outbox.action("k", "claim", "me", None):
        pass
    entry = outbox.get("k")
    assert entry is not None
    assert entry.state is State.DONE


def test_release_and_uncertain_are_what_the_body_decides(outbox: Outbox) -> None:
    with outbox.action("a", "claim", "me", 1) as call:
        call.release({"why": "refused"})
    with outbox.action("b", "claim", "me", 2) as call:
        call.uncertain()
    released, unsure = outbox.get("a"), outbox.get("b")
    assert released is not None
    assert unsure is not None
    assert (released.state, released.result) == (State.RELEASED, {"why": "refused"})
    assert unsure.state is State.UNCERTAIN
    assert [entry.key for entry in outbox.pending()] == ["b"]


def test_an_action_that_raises_leaves_its_intent_pending(outbox: Outbox) -> None:
    with pytest.raises(RuntimeError), outbox.action("k", "push", "me", None):
        raise RuntimeError
    entry = outbox.get("k")
    assert entry is not None
    assert entry.state is State.PENDING
    assert [each.key for each in outbox.pending()] == ["k"]


def test_a_key_is_recorded_once(outbox: Outbox) -> None:
    outbox.record("k", "claim", "me", {"n": 1})
    with pytest.raises(IntentExistsError):
        outbox.record("k", "claim", "other", {"n": 2})
    entry = outbox.get("k")
    assert entry is not None
    assert (entry.owner, entry.payload) == ("me", {"n": 1})


def test_admit_refuses_inside_the_intent_transaction_and_nothing_is_written(outbox: Outbox) -> None:
    class ClosedError(Exception):
        pass

    def gate(con: sqlite3.Connection) -> None:
        if con.execute("SELECT 1 FROM gate WHERE open=0").fetchone() is not None:
            raise ClosedError

    with outbox.db.write() as con:
        con.execute("INSERT INTO gate VALUES(0)")
    with pytest.raises(ClosedError):
        outbox.record("k", "claim", "me", None, admit=gate)
    assert outbox.get("k") is None


def test_an_unknown_kind_cannot_be_written(outbox: Outbox) -> None:
    with pytest.raises(StoreUnavailable):
        outbox.record("k", "misspelt", "me", None)


def test_a_step_inside_an_open_transaction_is_refused_so_the_intent_is_never_a_savepoint(store: Store, path: Path, schema: Schema) -> None:
    con = store.open_rw(path)
    assert con is not None
    outbox = Outbox(StoreConnection(lambda: con, schema.version, store.begin_immediate), "action")
    with outbox.db.write():
        with pytest.raises(InTransactionError):
            outbox.record("k", "claim", "me", None)
        with pytest.raises(InTransactionError), outbox.action("k", "claim", "me", None):
            pass
    assert outbox.get("k") is None
    con.close()


def test_a_table_name_must_be_an_identifier(store: Store, path: Path) -> None:
    with pytest.raises(ValueError, match="identifier"):
        outbox_ddl("a; DROP TABLE x")
    with pytest.raises(ValueError, match="identifier"):
        Outbox(store.connection(path), "a b")
