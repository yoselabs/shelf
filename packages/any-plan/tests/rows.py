"""Planted violations of the effect row: each line below must be rejected by the type checker.

The gate type-checks this file with every pinned ignore in place; an ignore that suppresses nothing is itself an error
(``unused-ignore``), so a checker that stops rejecting one of these turns the gate red. ``test_rows.py`` also runs the
checker on a copy with the ignores stripped and counts the errors.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import assert_never

from any_plan import Eff, Program, Read, Run, Sleep, do


def declares_read_only() -> Program[Read, int]:
    yield from do(Read(Path("f")))
    yield from do(Run(("x",), 1.0))  # pyrefly: ignore[invalid-yield]
    return 0


def declares_nothing() -> Program[Read, None]:
    yield from do(Sleep(1.0))  # pyrefly: ignore[invalid-yield]


def a_wrong_response_type() -> Program[Read, int]:
    got = yield from do(Read(Path("f")))
    return got  # pyrefly: ignore[bad-return]


def a_process_without_a_timeout() -> Program[Run, int]:
    return (yield from do(Run(("x",))))  # pyrefly: ignore[missing-argument]


# Effect<A, E, R> in one alias: success, expected errors (returned, flat union), requirements (the yield row).
@dataclass(frozen=True)
class NotFound:
    id: str


@dataclass(frozen=True)
class Unavailable:
    why: str


def lookup(ident: str) -> Eff[int, NotFound | Unavailable, Read | Run]:
    got = yield from do(Read(Path(ident)))
    if got is None:
        return NotFound(ident)
    if not got:
        return Unavailable("empty")
    return len(got)


def a_missing_requirement() -> Eff[int, NotFound, Read]:
    yield from do(Run(("x",), 1.0))  # pyrefly: ignore[invalid-yield]
    return 1


def an_undeclared_error() -> Eff[int, NotFound, Read]:
    yield from do(Read(Path("f")))
    return Unavailable("x")  # pyrefly: ignore[bad-return]


def an_unhandled_error_member(ident: str) -> Eff[int, NotFound | Unavailable, Read | Run]:
    found = yield from lookup(ident)
    match found:
        case int():
            return found
        case NotFound():
            return found
        case _:
            assert_never(found)  # pyrefly: ignore[bad-argument-type]


def every_member_handled(ident: str) -> Eff[int, NotFound, Read | Run]:
    found = yield from lookup(ident)
    match found:
        case int():
            return found
        case NotFound():
            return found
        case Unavailable():
            return 0
