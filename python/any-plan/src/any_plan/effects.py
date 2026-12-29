from __future__ import annotations

import math
from collections.abc import Callable, Generator
from dataclasses import dataclass
from pathlib import Path  # noqa: TC003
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
    path: Path


@dataclass(frozen=True, slots=True)
class Write:
    path: Path
    data: bytes


@dataclass(frozen=True, slots=True)
class Unlink:
    path: Path


@dataclass(frozen=True, slots=True)
class Acquire:
    path: Path
    timeout: float

    def __post_init__(self) -> None:
        _positive("Acquire", self.timeout)


@dataclass(frozen=True, slots=True)
class Release:
    path: Path


@dataclass(frozen=True, slots=True)
class Run:
    argv: tuple[str, ...]
    timeout: float

    def __post_init__(self) -> None:
        _positive("Run", self.timeout)


@dataclass(frozen=True, slots=True)
class Sleep:
    seconds: float


type Effect = Read | Write | Unlink | Acquire | Release | Run | Sleep

type Program[E, R] = Generator[E, Any, R]  # pyrefly: ignore[explicit-any]

type Eff[A, E, R] = Generator[R, Any, A | E]  # pyrefly: ignore[explicit-any]


def mutates(effect: Effect) -> bool:
    match effect:
        case Write() | Unlink():
            return True
        case Read() | Acquire() | Release() | Run() | Sleep():
            return False
        case _:
            assert_never(effect)


class PlanError(Exception):
    pass


class EffectFailedError(PlanError):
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
def do(effect: Effect) -> Generator[Effect, Any, Any]:  # pyrefly: ignore[explicit-any]
    return (yield effect)


def locked[E, R](path: Path, timeout: float, body: Callable[[], Program[E, R]]) -> Program[Acquire | E | Release, R]:
    yield Acquire(path, timeout)
    try:
        return (yield from body())
    finally:
        yield Release(path)
