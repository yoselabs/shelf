from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from any_failure_fp import backoff

if TYPE_CHECKING:
    from collections.abc import Callable


class RetryPolicy(Protocol):
    def delay(self, failed: int, rand: Callable[[], float]) -> float | None: ...


@dataclass(frozen=True)
class Exponential:
    max_attempts: int = 5
    base: float = 30.0
    cap: float = 3600.0

    def delay(self, failed: int, rand: Callable[[], float]) -> float | None:
        if failed >= self.max_attempts:
            return None
        return backoff(self.base, self.cap, failed - 1, rand)


@dataclass(frozen=True)
class Fixed:
    max_attempts: int
    seconds: float

    def delay(self, failed: int, rand: Callable[[], float]) -> float | None:  # noqa: ARG002
        return None if failed >= self.max_attempts else self.seconds


@dataclass(frozen=True)
class NoRetry:
    def delay(self, failed: int, rand: Callable[[], float]) -> float | None:  # noqa: ARG002
        return None
