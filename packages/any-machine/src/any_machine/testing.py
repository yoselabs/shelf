"""The proof a machine is well formed, for a consumer's own suite."""

from __future__ import annotations

from itertools import product
from typing import TYPE_CHECKING

from any_machine import BarCause, Barred, Shifted

if TYPE_CHECKING:
    from enum import StrEnum

    from any_machine import Machine


def check_machine[S: StrEnum, E: StrEnum](machine: Machine[S, E], states: type[S], events: type[E]) -> None:
    """Fail with every defect at once: a state nothing reaches from ``initial``, a non-terminal state with no way out, or a pair
    ``transition`` answers differently from the table (an undeclared move that works, a declared one that is barred).
    """
    problems: list[str] = []
    if not isinstance(machine.initial, states):
        problems.append(f"initial {machine.initial!r} is not a member of {states.__name__}")
    problems.extend(
        f"move {s!r} --{e!r}--> {a!r} names something outside the enums"
        for (s, e), a in machine.moves.items()
        if not (isinstance(s, states) and isinstance(e, events) and isinstance(a, states))
    )
    reached = {machine.initial}
    frontier = [machine.initial]
    while frontier:
        here = frontier.pop()
        for event in events:
            outcome = machine.transition(here, event)
            if isinstance(outcome, Shifted) and outcome.after not in reached:
                reached.add(outcome.after)
                frontier.append(outcome.after)
    problems.extend(f"unreachable state {s.value!r}" for s in states if s not in reached)
    for state in states:
        leaves = [e for e in events if isinstance(machine.transition(state, e), Shifted)]
        if not leaves and state not in machine.terminal:
            problems.append(f"dead end {state.value!r}: no way out and not declared terminal")
    for state, event in product(states, events):
        outcome = machine.transition(state, event)
        declared = machine.moves.get((state, event))
        if declared is None and not isinstance(outcome, Barred):
            problems.append(f"undeclared move {state.value!r} --{event.value}--> works")
        elif declared is not None and state not in machine.terminal and not (isinstance(outcome, Shifted) and outcome.after is declared):
            problems.append(f"declared move {state.value!r} --{event.value}--> {declared.value!r} is not made")
        elif isinstance(outcome, Barred) and state in machine.terminal and outcome.cause is not BarCause.TERMINAL:
            problems.append(f"terminal {state.value!r} bars {event.value!r} for the wrong cause")
    if problems:
        raise AssertionError("machine is not well formed:\n" + "\n".join(sorted(problems)))
