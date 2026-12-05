"""Applying a plan: order, the log, and the first refusal stopping the run."""

from __future__ import annotations

from typing import override

import pytest

from any_tracker import ApplyError, Held, Item, Policy, apply, plan
from any_tracker.testing import FakeTracker, Rig, tracker_contract
from any_tracker.tracker import failed

LABEL = "kb"


def item(key: str, title: str = "T", body: str = "b", *, owed: bool = True) -> Item:
    return Item(key, title, body, (LABEL,), owed, "ok")


def test_the_fake_meets_the_contract() -> None:
    def make() -> Rig:
        fake = FakeTracker()
        return Rig(fake, LABEL, fake.claim, fake.note)

    tracker_contract(make)


def test_apply_says_what_it_did_per_task(fake: FakeTracker) -> None:
    done = apply(fake, plan([item("a"), item("b")], []))
    assert [d.line for d in done] == ["create fake-1 a", "create fake-2 b"]


def test_a_stale_read_fails_loudly_and_stops_the_run(fake: FakeTracker) -> None:
    apply(fake, plan([item("a"), item("b")], []))
    held = fake.list(LABEL)
    fake.claim("fake-1")
    with pytest.raises(ApplyError) as failed:
        apply(fake, plan([item("a", "A2"), item("b", "B2")], held))
    assert failed.value.cause.kind == "stale"
    assert failed.value.done == ()
    assert fake.tasks["fake-2"].title == "T"


def test_a_stale_read_never_makes_a_duplicate(fake: FakeTracker) -> None:
    stale_view = plan([item("a")], [])
    apply(fake, stale_view)
    with pytest.raises(ApplyError) as failed:
        apply(fake, stale_view)
    assert failed.value.cause.kind == "key_held"
    assert len(fake.tasks) == 1


def test_a_close_refreshes_comments_then_closes(fake: FakeTracker) -> None:
    apply(fake, plan([item("a")], []))
    fake.claim("fake-1")
    apply(fake, plan([], fake.list(LABEL)))
    assert (fake.tasks["fake-1"].closed, fake.tasks["fake-1"].notes) == (True, 1)
    apply(fake, plan([item("b")], []))
    apply(fake, plan([item("b", "Final", owed=False)], fake.list(LABEL)))
    assert (fake.tasks["fake-2"].title, fake.tasks["fake-2"].closed) == ("Final", True)


def test_a_reopen_refreshes_the_text(fake: FakeTracker) -> None:
    apply(fake, plan([item("a")], []))
    apply(fake, plan([], fake.list(LABEL)))
    apply(fake, plan([item("a", "Back")], fake.list(LABEL), Policy(closed_owed="reopen")))
    assert (fake.tasks["fake-1"].closed, fake.tasks["fake-1"].title) == (False, "Back")


class _Refusing(FakeTracker):
    """A tracker whose close is refused, as bd refuses a non-assignee that does not force."""

    @override
    def close(self, held: Held, reason: str, /) -> Held:
        msg = f"{held.id} is held by someone else"
        raise failed(msg)


def test_a_refused_close_leaves_no_comment_saying_it_closed() -> None:
    tracker = _Refusing()
    apply(tracker, plan([item("a")], []))
    tracker.claim("fake-1")
    with pytest.raises(ApplyError) as refused:
        apply(tracker, plan([], tracker.list(LABEL)))
    assert refused.value.kind == "failed"
    assert (tracker.tasks["fake-1"].closed, tracker.tasks["fake-1"].notes) == (False, 0)


def test_a_key_held_is_refused_and_the_run_goes_on_to_the_other_keys() -> None:
    tracker = FakeTracker()
    apply(tracker, plan([item("a")], []))
    stale_view = plan([item("a"), item("b"), item("c")], [])
    with pytest.raises(ApplyError) as refused:
        apply(tracker, stale_view)
    assert refused.value.kind == "key_held"
    assert [d.line for d in refused.value.done] == ["create fake-2 b", "create fake-3 c"]
    assert len(refused.value.refusals) == 1


def test_a_sync_closed_task_that_is_owed_again_is_set_back_to_work() -> None:
    tracker = FakeTracker()
    apply(tracker, plan([item("a")], []))
    apply(tracker, plan([], tracker.list(LABEL)))
    again = plan([item("a")], tracker.list(LABEL))
    assert [type(s).__name__ for s in again.steps] == ["Reopen"]
    apply(tracker, again)
    assert not tracker.tasks["fake-1"].closed
