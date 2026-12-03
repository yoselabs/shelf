"""The effects: frozen requests a program yields, and the one door each dangerous library gets.

``Run`` and ``Acquire`` have no un-timed form: the timeout is a required field, checked to be a positive finite number.
A program's declared yield type is its effect row, so ``Program[Read | Run, int]`` may yield only those two.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Generator
from dataclasses import dataclass
from pathlib import Path  # noqa: TC003 - dataclass field types are read at runtime by nothing, but kept importable for callers
from typing import Any, assert_never, overload

__all__ = [
    "Acquire",
    "Eff",
    "Effect",
    "EffectFailedError",
    "PlanError",
    "Program",
    "Read",
    "Release",
    "Run",
    "Sleep",
    "Unlink",
    "Write",
    "do",
    "locked",
]


def _positive(name: str, seconds: float) -> None:
    if not (math.isfinite(seconds) and seconds > 0):
        msg = f"{name} timeout must be a positive finite number of seconds, got {seconds!r}"
        raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class Read:
    """Bytes of the file at ``path``; the response is ``None`` when it does not exist."""

    path: Path


@dataclass(frozen=True, slots=True)
class Write:
    """Replace the file at ``path`` atomically with ``data``."""

    path: Path
    data: bytes


@dataclass(frozen=True, slots=True)
class Unlink:
    """Remove the file at ``path``; a missing file is not an error."""

    path: Path


@dataclass(frozen=True, slots=True)
class Acquire:
    """Take the exclusive cross-process lock ``path``, waiting at most ``timeout`` seconds; a timeout fails the effect."""

    path: Path
    timeout: float

    def __post_init__(self) -> None:
        _positive("Acquire", self.timeout)


@dataclass(frozen=True, slots=True)
class Release:
    """Release the lock ``path`` this program holds."""

    path: Path


@dataclass(frozen=True, slots=True)
class Run:
    """Run ``argv`` to its end or ``timeout`` seconds; the response is its exit code (124 on a timeout)."""

    argv: tuple[str, ...]
    timeout: float

    def __post_init__(self) -> None:
        _positive("Run", self.timeout)


@dataclass(frozen=True, slots=True)
class Sleep:
    """Wait ``seconds`` (virtual under the simulation)."""

    seconds: float


type Effect = Read | Write | Unlink | Acquire | Release | Run | Sleep

# The send type is what each effect answers; do() gives each call its own, the row only names what is yielded.
type Program[E, R] = Generator[E, Any, R]  # pyrefly: ignore[explicit-any]  # Any: boundary: send is per-call

# Effect<A, E, R>: success A, expected errors E (flat union, returned, narrowed by match + assert_never), requirements R (the yield row).
type Eff[A, E, R] = Generator[R, Any, A | E]  # pyrefly: ignore[explicit-any]  # Any: boundary: send is per-call


def mutates(effect: Effect) -> bool:
    """Whether ``effect`` changes the world other programs see (a file written or removed)."""
    match effect:
        case Write() | Unlink():
            return True
        case Read() | Acquire() | Release() | Run() | Sleep():
            return False
        case _:
            assert_never(effect)


class PlanError(Exception):
    """Base of every error this package raises."""


class EffectFailedError(PlanError):
    """An effect failed (a missing directory, a lock timeout, an injected fault); thrown into the program at its ``yield``."""

    def __init__(self, effect: Effect) -> None:
        super().__init__(f"effect failed: {effect!r}")
        self.effect = effect


@overload
def do(effect: Read) -> Generator[Read, bytes | None, bytes | None]: ...
@overload
def do(effect: Write) -> Generator[Write, None, None]: ...
@overload
def do(effect: Unlink) -> Generator[Unlink, None, None]: ...
@overload
def do(effect: Run) -> Generator[Run, int, int]: ...
@overload
def do(effect: Sleep) -> Generator[Sleep, None, None]: ...
def do(effect: Effect) -> Generator[Effect, Any, Any]:  # pyrefly: ignore[explicit-any]  # Any: boundary: one body behind five typed overloads
    """``yield from do(Read(p))``: yield the effect and hand back its typed response.

    ``Acquire`` and ``Release`` have no overload: a lock is taken through :func:`locked`, which releases on every path.
    """
    return (yield effect)


def locked[E, R](path: Path, timeout: float, body: Callable[[], Program[E, R]]) -> Program[Acquire | E | Release, R]:
    """Run ``body()`` holding the lock ``path``; the release is on every path (return, failed effect, bug), written once, here."""
    yield Acquire(path, timeout)
    try:
        return (yield from body())
    finally:
        yield Release(path)
