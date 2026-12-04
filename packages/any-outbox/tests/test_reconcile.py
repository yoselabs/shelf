"""After a crash: adopt by one compare-and-swap, ask the world, finish, release or stay uncertain."""

from __future__ import annotations

from typing import TYPE_CHECKING

from any_outbox import Entry, Observed, Outbox, State

if TYPE_CHECKING:
    from pathlib import Path

    from sqlite_store import Store


def _crashed(outbox: Outbox, key: str = "k") -> Entry:
    return outbox.record(key, "push", "dead", {"ref": key})


def test_the_world_decides_finish_release_or_uncertain(outbox: Outbox) -> None:
    for key in ("yes", "no", "maybe"):
        _crashed(outbox, key)
    answers = {"yes": Observed.HAPPENED, "no": Observed.ABSENT, "maybe": Observed.UNKNOWN}
    for entry in outbox.pending():
        settled = outbox.reconcile(entry, "me", lambda adopted: answers[adopted.key])
        assert settled is not None
    states = {key: (outbox.get(key) or _crashed(outbox, "x")).state for key in answers}
    assert states == {"yes": State.DONE, "no": State.RELEASED, "maybe": State.UNCERTAIN}
    assert [entry.key for entry in outbox.pending()] == ["maybe"]


def test_a_competing_reconciler_sees_the_entry_as_unresolved_and_asks_nothing(outbox: Outbox) -> None:
    stale = _crashed(outbox)
    asked: list[str] = []
    assert outbox.adopt(stale, "first") is not None
    assert outbox.reconcile(stale, "second", lambda e: asked.append(e.key) or Observed.HAPPENED) is None
    assert asked == []
    entry = outbox.get("k")
    assert entry is not None
    assert (entry.state, entry.owner, entry.rev) == (State.PENDING, "first", 1)


def test_the_world_is_asked_with_no_transaction_and_after_the_adoption_is_durable(outbox: Outbox) -> None:
    entry = _crashed(outbox)
    seen: list[tuple[bool, str]] = []

    def world(adopted: Entry) -> Observed:
        with outbox.db.read() as con:
            seen.append((con.in_transaction, (outbox.get(adopted.key) or adopted).owner))
        return Observed.HAPPENED

    assert outbox.reconcile(entry, "me", world) is not None
    assert seen == [(False, "me")]


def test_the_owner_that_lost_the_entry_cannot_finish_it(outbox: Outbox) -> None:
    mine = _crashed(outbox)
    assert outbox.adopt(mine, "reconciler") is not None
    assert outbox.finish(mine) is None
    assert outbox.release(mine) is None
    assert outbox.uncertain(mine) is None
    entry = outbox.get("k")
    assert entry is not None
    assert entry.state is State.PENDING


def test_uncertain_entries_are_adopted_again_and_can_settle_later(outbox: Outbox) -> None:
    entry = _crashed(outbox)
    unsure = outbox.reconcile(entry, "a", lambda _e: Observed.UNKNOWN)
    assert unsure is not None
    assert unsure.state is State.UNCERTAIN
    later = outbox.reconcile(unsure, "b", lambda _e: Observed.HAPPENED)
    assert later is not None
    assert later.state is State.DONE
    assert later.rev == 4


def test_a_pass_settles_the_abandoned_and_leaves_live_owners_and_uncertain_answers_unresolved(outbox: Outbox) -> None:
    _crashed(outbox, "alive")
    _crashed(outbox, "gone")
    _crashed(outbox, "doubt")
    answers = {"gone": Observed.HAPPENED, "doubt": Observed.UNKNOWN}
    unresolved = outbox.reconcile_pending(
        "me", lambda e: answers[e.key], lambda e: e.key != "alive"
    )
    assert sorted((e.key, e.state) for e in unresolved) == [("alive", State.PENDING), ("doubt", State.UNCERTAIN)]
    gone = outbox.get("gone")
    assert gone is not None
    assert gone.state is State.DONE


def test_an_intact_restart_continues_from_a_fresh_connection(outbox: Outbox, store: Store, path: Path) -> None:
    _crashed(outbox)
    store.close_shared()
    restarted = Outbox(store.connection(path), "action")
    assert [e.key for e in restarted.pending()] == ["k"]
    assert restarted.reconcile_pending("me", lambda _e: Observed.ABSENT, lambda _e: True) == ()
    released = restarted.get("k")
    assert released is not None
    assert released.state is State.RELEASED
