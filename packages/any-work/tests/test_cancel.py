"""Cancellation: a pending key is dropped, a claimed key is flagged in the table, the race with finish has one outcome."""

from __future__ import annotations

from typing import TYPE_CHECKING

from any_work import AlreadyFinal, Cancelled, CancelRequested, Failure, Item, Kind, State, Status, UnknownKey, Work

if TYPE_CHECKING:
    from any_work.testing import ManualClock


def test_a_pending_key_nobody_holds_becomes_cancelled_for_good(work: Work, clock: ManualClock) -> None:
    work.add([Item("a")])
    assert work.cancel_key("a") == Cancelled("a")
    clock.now += 1_000_000
    assert work.claim() is None
    assert work.progress().by_status[Status.CANCELLED] == 1
    row = work.state("a")
    assert row is not None
    assert row.state is State.CANCELLED


def test_unknown_and_finished_keys_are_values_not_errors(work: Work) -> None:
    work.add([Item("done"), Item("gone"), Item("again")])
    for key, failure in (("done", None), ("gone", Failure(Kind.PERMANENT, "x"))):
        c = work.claim()
        assert c is not None
        assert c.key == key
        c.finish(failure)
    assert work.cancel_key("again") == Cancelled("again")
    assert work.cancel_key("nope") == UnknownKey("nope")
    assert work.cancel_key("done") == AlreadyFinal("done", Status.DONE)
    assert work.cancel_key("gone") == AlreadyFinal("gone", Status.PERMANENT)
    assert work.cancel_key("again") == AlreadyFinal("again", Status.CANCELLED)


def test_a_claimed_key_records_the_request_and_ends_cancelled_without_retry(work: Work) -> None:
    work.add([Item("k")])
    c = work.claim()
    assert c is not None
    assert not c.cancel_requested()
    assert work.cancel_key("k") == CancelRequested("k")
    assert c.cancel_requested()
    c.finish_cancelled()
    row = work.state("k")
    assert row is not None
    assert (row.state, row.attempts) == (State.CANCELLED, 1)


def test_a_failure_after_the_request_is_the_cancel_not_a_retry(work: Work) -> None:
    work.add([Item("k")])
    c = work.claim()
    assert c is not None
    assert work.cancel_key("k") == CancelRequested("k")
    c.finish(Failure(Kind.TRANSIENT, "stopped mid-way"))
    row = work.state("k")
    assert row is not None
    assert (row.state, row.last_error) == (State.CANCELLED, "stopped mid-way")


def test_cancel_racing_finish_ok_the_finished_work_wins(work: Work) -> None:
    work.add([Item("k")])
    c = work.claim()
    assert c is not None
    assert work.cancel_key("k") == CancelRequested("k")
    c.finish()  # the handler completed before it noticed
    row = work.state("k")
    assert row is not None
    assert row.state is State.DONE
    assert work.cancel_key("k") == AlreadyFinal("k", Status.DONE)


def test_cancel_after_finish_is_already_final(work: Work) -> None:
    work.add([Item("k")])
    c = work.claim()
    assert c is not None
    c.finish()
    assert work.cancel_key("k") == AlreadyFinal("k", Status.DONE)


def test_a_request_on_a_key_whose_owner_released_it_cancels_at_the_next_claim(work: Work) -> None:
    work.add([Item("k"), Item("other")])
    c = work.claim()
    assert c is not None
    assert work.cancel_key("k") == CancelRequested("k")
    c.release()  # the owner went away without acting on the request
    nxt = work.claim()
    assert nxt is not None
    assert nxt.key == "other"
    row = work.state("k")
    assert row is not None
    assert row.state is State.CANCELLED
    nxt.release()
