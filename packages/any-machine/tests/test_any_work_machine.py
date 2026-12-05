"""any-work's Status machine, written in any-machine and held to any-work's real behaviour.

CLAIMED is derived from the key's flock and never stored (any_work.State), so it is not a state of this table.
"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING

import pytest
from any_work import AlreadyFinal, Failure, Item, Kind, Status

from any_machine import BarCause, Barred, Machine, Shifted
from any_machine.testing import check_machine

if TYPE_CHECKING:
    from any_work import Work
    from any_work.testing import ManualClock


class Outcome(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED_PERMANENT = "failed_permanent"
    FAILED_RETRYABLE = "failed_retryable"
    RETRIES_EXHAUSTED = "retries_exhausted"
    CANCELLED = "cancelled"


WORK = Machine(
    {
        (Status.PENDING, Outcome.SUCCEEDED): Status.DONE,
        (Status.PENDING, Outcome.FAILED_PERMANENT): Status.PERMANENT,
        (Status.PENDING, Outcome.FAILED_RETRYABLE): Status.PENDING,
        (Status.PENDING, Outcome.RETRIES_EXHAUSTED): Status.QUARANTINED,
        (Status.PENDING, Outcome.CANCELLED): Status.CANCELLED,
    },
    initial=Status.PENDING,
    terminal=frozenset({Status.DONE, Status.PERMANENT, Status.QUARANTINED, Status.CANCELLED}),
)


def test_the_table_has_no_unreachable_state_no_dead_end_and_no_undeclared_move() -> None:
    check_machine(WORK, Status, Outcome)


def _stored(work: Work, key: str) -> Status:
    row = work.state(key)
    assert row is not None
    return Status(row.state.value)


def _finish(work: Work, failure: Failure | None) -> None:
    claimed = work.claim()
    assert claimed is not None
    claimed.finish(failure)


def _drive(work: Work, clock: ManualClock, outcome: Outcome) -> None:
    """Make any-work do what ``outcome`` names to the pending key 'k'; the fixture's policy quarantines the third transient failure."""
    transient = Failure(Kind.TRANSIENT, "flaky")
    match outcome:
        case Outcome.SUCCEEDED:
            _finish(work, None)
        case Outcome.FAILED_PERMANENT:
            _finish(work, Failure(Kind.PERMANENT, "bad input"))
        case Outcome.FAILED_RETRYABLE:
            _finish(work, transient)
        case Outcome.RETRIES_EXHAUSTED:
            for _ in range(3):
                _finish(work, transient)
                clock.now += 1_000
        case Outcome.CANCELLED:
            work.cancel_key("k")


@pytest.mark.parametrize("outcome", list(Outcome))
def test_any_work_ends_where_the_table_says_for_every_outcome(work: Work, clock: ManualClock, outcome: Outcome) -> None:
    work.add([Item("k")])
    expected = WORK.transition(Status.PENDING, outcome)
    assert isinstance(expected, Shifted)
    _drive(work, clock, outcome)
    assert _stored(work, "k") is expected.after


@pytest.mark.parametrize("final", sorted(WORK.terminal))
def test_a_final_status_cannot_be_left_in_the_table_or_by_cancelling_in_any_work(work: Work, clock: ManualClock, final: Status) -> None:
    outcome = next(o for o in Outcome if WORK.moves[(Status.PENDING, o)] is final)
    work.add([Item("k")])
    _drive(work, clock, outcome)
    assert work.cancel_key("k") == AlreadyFinal("k", final)
    assert work.claim() is None
    for event in Outcome:
        assert WORK.transition(final, event) == Barred(final, event, BarCause.TERMINAL)
    assert _stored(work, "k") is final
