"""The gate: new work is refused once a drain is requested, and nothing is recorded by a refused admission."""

from __future__ import annotations

import pytest
from any_outbox import Outbox, State

from any_drain import Boundary, Gate, GateClosedError, Phase


def test_an_open_gate_admits_and_a_requested_drain_refuses_without_recording(gate: Gate, outbox: Outbox) -> None:
    assert gate.boundary() == Boundary(0, Phase.OPEN)
    outbox.record("a", "claim", "me", {}, admit=gate.admit)
    assert gate.request() == Boundary(1, Phase.DRAINING)
    with pytest.raises(GateClosedError):
        outbox.record("b", "claim", "me", {}, admit=gate.admit)
    with pytest.raises(GateClosedError), outbox.action("c", "claim", "me", {}, admit=gate.admit):
        pytest.fail("the body must not run behind a closed gate")
    assert [entry.key for entry in outbox.pending()] == ["a"]
    assert outbox.get("b") is None


def test_work_admitted_before_the_request_may_still_finish(gate: Gate, outbox: Outbox) -> None:
    entry = outbox.record("a", "claim", "me", {}, admit=gate.admit)
    gate.request()
    assert not gate.complete(1)  # unfinished work blocks completion
    settled = outbox.finish(entry)
    assert settled is not None and settled.state is State.DONE
    assert gate.complete(1) and gate.boundary() == Boundary(1, Phase.COMPLETE)


def test_a_second_request_joins_the_first(gate: Gate) -> None:
    assert gate.request() == gate.request() == Boundary(1, Phase.DRAINING)


def test_a_stale_generation_cannot_complete_or_admit(gate: Gate, outbox: Outbox) -> None:
    gate.request()
    assert not gate.complete(7)
    assert gate.complete(1)
    reopened = gate.reopen(Boundary(1, Phase.COMPLETE))
    assert reopened == Boundary(2, Phase.OPEN)
    with pytest.raises(GateClosedError):
        outbox.record("old", "claim", "scheduler", {}, admit=gate.admit_at(0))
    outbox.record("new", "claim", "scheduler", {}, admit=gate.admit_at(2))


def test_reopen_needs_the_exact_complete_boundary_and_no_unfinished_entry(gate: Gate, outbox: Outbox) -> None:
    gate.request()
    assert gate.reopen(Boundary(1, Phase.DRAINING)) is None
    assert gate.complete(1)
    outbox.record("late", "claim", "me", {})  # written around the gate: the reopen still sees it
    assert gate.reopen(Boundary(1, Phase.COMPLETE)) is None
    assert not gate.drained()
