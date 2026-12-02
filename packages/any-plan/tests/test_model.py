"""The model interpreter: every outcome of every effect, an invariant per path."""

from __future__ import annotations

from pathlib import Path
from typing import get_args

import pytest

from any_plan import (
    DEFAULT_OUTCOMES,
    FAIL,
    Acquire,
    Effect,
    ExplosionError,
    Program,
    Read,
    Release,
    Run,
    balanced_locks,
    do,
    explore,
    locked,
    violations,
)

LOCK = Path("l")


def job(*, fixed: bool) -> Program[Acquire | Release | Run, int]:
    yield Acquire(LOCK, 5.0)
    rc = yield from do(Run(("build",), 60.0))
    if rc != 0 and not fixed:
        return rc  # the plan-as-data bug: the lock leaks on the failure path
    yield Release(LOCK)
    return rc


def test_the_failure_path_leak_is_found() -> None:
    outcomes = explore(lambda: job(fixed=False), outcomes={Acquire: (None,), Release: (None,), Run: (0, 1)})
    assert len(outcomes) == 2
    assert [v.outcome.returned for v in violations(outcomes, (balanced_locks,))] == [1]


def test_the_fixed_program_has_no_violation() -> None:
    outcomes = explore(lambda: job(fixed=True), outcomes={Acquire: (None,), Release: (None,), Run: (0, 1)})
    assert violations(outcomes, (balanced_locks,)) == []


def test_a_failed_effect_is_thrown_into_the_program() -> None:
    def prog() -> Program[Read, str]:
        try:
            yield from do(Read(Path("f")))
        except Exception as error:  # noqa: BLE001 - the test names the type below
            return type(error).__name__
        return "ok"

    got = {o.returned for o in explore(prog, outcomes={Read: (b"x", FAIL)})}
    assert got == {"ok", "EffectFailedError"}


def test_enumeration_is_capped() -> None:
    def prog() -> Program[Run, None]:
        for _ in range(12):
            yield from do(Run(("x",), 1.0))

    with pytest.raises(ExplosionError):
        explore(prog, outcomes={Run: (0, 1, 2)}, max_paths=1000)  # 3**12 paths


def test_an_effect_without_outcomes_is_refused() -> None:
    def prog() -> Program[Read, None]:
        yield from do(Read(Path("f")))

    with pytest.raises(KeyError):
        explore(prog, outcomes={})


def test_a_bug_is_not_an_outcome() -> None:
    def prog() -> Program[Read, None]:
        yield from do(Read(Path("f")))
        raise ZeroDivisionError

    with pytest.raises(ZeroDivisionError):  # a defect leaves the error channel: explore does not fold it into a path
        explore(prog, outcomes={Read: (b"x",)})


def test_locked_is_balanced_on_every_path_even_when_the_body_fails() -> None:
    def body() -> Program[Run, int]:
        return (yield from do(Run(("x",), 1.0)))

    def prog() -> Program[Acquire | Run | Release, int]:
        return (yield from locked(LOCK, 5.0, body))

    outcomes = explore(prog, outcomes={Acquire: (None, FAIL), Release: (None,), Run: (0, FAIL)})
    assert len(outcomes) == 3
    assert violations(outcomes, (balanced_locks,)) == []


def test_the_default_outcomes_cover_every_effect() -> None:
    assert set(DEFAULT_OUTCOMES) == set(get_args(Effect.__value__))
