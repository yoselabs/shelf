"""Applying a plan: order, the log, and the first refusal stopping the run."""

from __future__ import annotations

import pytest

from any_tracker import ApplyError, Item, Policy, apply, plan
from any_tracker.testing import FakeTracker, Rig, tracker_contract

LABEL = "kb"


def item(key: str, title: str = "T", body: str = "b", *, owed: bool = True) -> Item:
    return Item(key, title, body, (LABEL,), owed)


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
    assert (fake.tasks["fake-1"].closed, fake.tasks["fake-1"].comments) == (True, 1)
    apply(fake, plan([item("b")], []))
    apply(fake, plan([item("b", "Final", owed=False)], fake.list(LABEL)))
    assert (fake.tasks["fake-2"].title, fake.tasks["fake-2"].closed) == ("Final", True)


def test_a_reopen_refreshes_the_text(fake: FakeTracker) -> None:
    apply(fake, plan([item("a")], []))
    apply(fake, plan([], fake.list(LABEL)))
    apply(fake, plan([item("a", "Back")], fake.list(LABEL), Policy(closed_owed="reopen")))
    assert (fake.tasks["fake-1"].closed, fake.tasks["fake-1"].title) == (False, "Back")
