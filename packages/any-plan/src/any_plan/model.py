"""The model interpreter: run a program under every outcome of every effect and check an invariant on each path.

A generator cannot fork, so each path re-runs the program from the start with the responses chosen so far (replay) and
branches where the program next yields. ``FAIL`` as a response is thrown into the program as :class:`EffectFailedError`.
The number of paths is the product of the outcome counts along each path, so ``max_paths`` and ``max_depth`` bound it.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from typing import TYPE_CHECKING

from any_plan.effects import Acquire, EffectFailedError, PlanError, Read, Release, Run, Sleep, Unlink, Write

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from pathlib import Path

    from any_plan.effects import Effect, Program

__all__ = [
    "DEFAULT_OUTCOMES",
    "FAIL",
    "ExplosionError",
    "Fail",
    "Outcome",
    "Violation",
    "balanced_locks",
    "explore",
    "locked_effects",
    "violations",
]


@dataclass(frozen=True, slots=True)
class Fail:
    """The response meaning "this effect fails"."""


FAIL = Fail()

DEFAULT_OUTCOMES: Mapping[type, tuple[object, ...]] = {
    Read: (b"x", None, FAIL),
    Write: (None, FAIL),
    Unlink: (None, FAIL),
    Acquire: (None, FAIL),
    Release: (None,),
    Run: (0, 1, 124),
    Sleep: (None,),
}


class ExplosionError(PlanError):
    """The enumeration went past ``max_paths`` or ``max_depth``."""


@dataclass(frozen=True, slots=True)
class Outcome:
    """One path: the effects yielded in order, the response each got (``FAIL`` or a value), and what the program returned
    or the failure that escaped it."""

    trace: tuple[Effect, ...]
    responses: tuple[object, ...]
    returned: object
    raised: EffectFailedError | None


@dataclass(frozen=True, slots=True)
class Violation:
    invariant: str
    message: str
    outcome: Outcome


type Invariant = Callable[[Outcome], str | None]


def _replay(make: Callable[[], Program[Effect, object]], responses: Sequence[object]) -> tuple[Outcome | None, Effect | None]:
    gen = make()
    trace: list[Effect] = []
    try:
        pending = next(gen)
        for response in responses:
            trace.append(pending)
            pending = gen.throw(EffectFailedError(pending)) if response is FAIL else gen.send(response)
    except StopIteration as stop:
        return Outcome(tuple(trace), tuple(responses), stop.value, None), None
    except EffectFailedError as error:
        return Outcome(tuple(trace), tuple(responses), None, error), None
    trace.append(pending)
    # An unfinished program is dropped here; closing it runs its `finally`, and a `finally` that yields an effect
    # (a Release) answers GeneratorExit with a yield, which Python reports as RuntimeError. That path is a branch point, not a run.
    with contextlib.suppress(RuntimeError):
        gen.close()
    return Outcome(tuple(trace), tuple(responses), None, None), pending


def explore(
    make: Callable[[], Program[Effect, object]],
    outcomes: Mapping[type, tuple[object, ...]] = DEFAULT_OUTCOMES,
    *,
    max_paths: int = 20_000,
    max_depth: int = 64,
) -> list[Outcome]:
    """Every finished path of ``make()`` under ``outcomes`` (effect type -> the responses it may give)."""
    done: list[Outcome] = []
    stack: list[tuple[object, ...]] = [()]
    while stack:
        responses = stack.pop()
        if len(responses) > max_depth:
            msg = f"a path went past {max_depth} effects"
            raise ExplosionError(msg)
        finished, pending = _replay(make, responses)
        if pending is None:
            assert finished is not None  # noqa: S101 - _replay returns exactly one of the two
            done.append(finished)
            if len(done) > max_paths:
                msg = f"more than {max_paths} paths"
                raise ExplosionError(msg)
            continue
        stack.extend((*responses, response) for response in reversed(outcomes[type(pending)]))
    return done


def balanced_locks(outcome: Outcome) -> str | None:
    """Every ``Acquire`` that succeeded is released by the end of the path, whether it returned or failed."""
    held: list[Path] = []
    for effect, response in zip(outcome.trace, outcome.responses, strict=False):
        if isinstance(effect, Acquire) and response is not FAIL:
            held.append(effect.path)
        elif isinstance(effect, Release) and effect.path in held:
            held.remove(effect.path)
    return f"lock still held at the end: {held[0]}" if held else None


def locked_effects(outcome: Outcome) -> str | None:
    """A ``Write`` or ``Unlink`` happens only while a lock is held (a ``Read`` is free: a peek takes no lock)."""
    held = 0
    for index, (effect, response) in enumerate(zip(outcome.trace, outcome.responses, strict=False)):
        if isinstance(effect, Acquire) and response is not FAIL:
            held += 1
        elif isinstance(effect, Release):
            held -= 1
        elif isinstance(effect, (Write, Unlink)) and held <= 0:
            return f"{type(effect).__name__} at step {index} with no lock held"
    return None


def violations(outcomes: Iterable[Outcome], invariants: Iterable[Invariant]) -> list[Violation]:
    """Every (invariant, path) pair the invariant rejects."""
    checks = tuple(invariants)
    return [Violation(check.__name__, message, o) for o in outcomes for check in checks if (message := check(o)) is not None]
