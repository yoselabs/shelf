"""Retry policies: injected, overridable per kind and per item; no retry is expressible."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from any_work import Exponential, Failure, Fixed, Item, Kind, NoRetry, State, UnknownPolicyError, Work

if TYPE_CHECKING:
    from pathlib import Path

    from any_work.testing import ManualClock


def fail_once(work: Work, clock: ManualClock) -> None:
    clock.now += 10_000
    c = work.claim()
    assert c is not None
    c.finish(Failure(Kind.TRANSIENT, "boom"))


def test_policies_answer_with_a_delay_or_none() -> None:
    rand = lambda: 0.5  # noqa: E731
    assert Exponential(max_attempts=3, base=10, cap=100).delay(1, rand) == 10
    assert Exponential(max_attempts=3, base=10, cap=100).delay(3, rand) is None
    assert Fixed(max_attempts=2, seconds=7).delay(1, rand) == 7
    assert Fixed(max_attempts=2, seconds=7).delay(2, rand) is None
    assert NoRetry().delay(1, rand) is None


def test_no_retry_quarantines_on_the_first_transient_failure(tmp_path: Path, clock: ManualClock) -> None:
    work = Work(tmp_path / "w.db", tmp_path / "l", clock=clock, retry=NoRetry())
    work.add([Item("k")])
    fail_once(work, clock)
    row = work.state("k")
    assert row is not None
    assert row.state is State.QUARANTINED
    work.close()


def test_a_kind_and_an_item_override_the_default(tmp_path: Path, clock: ManualClock) -> None:
    work = Work(
        tmp_path / "w.db",
        tmp_path / "l",
        clock=clock,
        retry=Fixed(max_attempts=3, seconds=5),
        kind_retry={"render": NoRetry()},
        policies={"patient": Fixed(max_attempts=3, seconds=60)},
    )
    work.add([Item("plain"), Item("r", kind="render"), Item("p", kind="render", retry="patient")])
    for _ in range(3):
        fail_once(work, clock)
    got = {r.key: (r.state, r.attempts) for r in work.rows()}
    assert got["r"] == (State.QUARANTINED, 1)  # the kind's policy
    assert got["plain"][0] is State.PENDING  # the default
    assert got["p"][0] is State.PENDING  # the item's policy beats the kind's
    work.close()


def test_an_item_naming_an_unknown_policy_is_refused_at_enqueue(work: Work) -> None:
    with pytest.raises(UnknownPolicyError):
        work.add([Item("k", retry="nope")])
    assert work.progress().total == 0


def test_a_row_whose_policy_name_the_table_lost_raises_the_package_error_on_failure(tmp_path: Path, clock: ManualClock) -> None:
    named = Work(tmp_path / "w.db", tmp_path / "l", clock=clock, policies={"patient": NoRetry()})
    named.add([Item("k", retry="patient")])
    named.close()
    bare = Work(tmp_path / "w.db", tmp_path / "l", clock=clock)
    with pytest.raises(UnknownPolicyError):
        fail_once(bare, clock)
    bare.close()
