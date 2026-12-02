"""The pilot: the model interpreter on any-mailbox's failure paths."""

from __future__ import annotations

from pathlib import Path

from any_plan import FAIL, Acquire, Release, Write, balanced_locks, explore, locked_effects, violations
from any_plan.pilot_mailbox import post, take, take_leaks_on_failure, take_unlocked

PATH, LOCK = Path("box"), Path("box.lock")
INVARIANTS = (balanced_locks, locked_effects)


def test_take_holds_every_invariant_on_every_outcome() -> None:
    outcomes = explore(lambda: take(PATH, LOCK))
    assert len(outcomes) == 8  # read None/fail, acquire fail, then read fail or (2 values x unlink ok/fail)
    assert violations(outcomes, INVARIANTS) == []


def test_post_holds_every_invariant_on_every_outcome() -> None:
    outcomes = explore(lambda: post(PATH, LOCK, lambda old: (old or b"") + b"!"))
    assert violations(outcomes, INVARIANTS) == []
    assert any(isinstance(step, Write) for o in outcomes for step in o.trace)


def test_the_model_finds_the_lock_a_failed_unlink_leaks() -> None:
    found = violations(explore(lambda: take_leaks_on_failure(PATH, LOCK)), INVARIANTS)
    assert found
    assert {v.invariant for v in found} == {"balanced_locks"}
    leaked = found[0].outcome
    assert isinstance(leaked.trace[0], Acquire)
    assert leaked.responses[-1] is FAIL, "the path ends at a failed effect with the lock held; the program never reached Release"
    assert not any(isinstance(step, Release) for step in leaked.trace)


def test_the_model_finds_a_removal_outside_the_lock() -> None:
    found = violations(explore(lambda: take_unlocked(PATH, LOCK)), INVARIANTS)
    assert {v.invariant for v in found} == {"locked_effects"}
