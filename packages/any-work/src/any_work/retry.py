"""When a failed key tries again: a policy is a value the table asks, one type per behaviour."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from any_failure_fp import backoff

if TYPE_CHECKING:
    from collections.abc import Callable


class RetryPolicy(Protocol):
    """Decides what follows a transient or unknown failure."""

    def delay(self, failed: int, rand: Callable[[], float]) -> float | None:
        """Seconds until the next try after the ``failed``-th failure (1 for the first), or None to quarantine the key."""
        ...


@dataclass(frozen=True)
class Exponential:
    """``base * 2**(failed-1)`` seconds, capped at ``cap``, with jitter; the ``max_attempts``-th failure quarantines."""

    max_attempts: int = 5
    base: float = 30.0
    cap: float = 3600.0

    def delay(self, failed: int, rand: Callable[[], float]) -> float | None:
        if failed >= self.max_attempts:
            return None
        return backoff(self.base, self.cap, failed - 1, rand)


@dataclass(frozen=True)
class Fixed:
    """The same ``seconds`` between tries; the ``max_attempts``-th failure quarantines."""

    max_attempts: int
    seconds: float

    def delay(self, failed: int, rand: Callable[[], float]) -> float | None:  # noqa: ARG002 - the protocol passes rand to every policy
        return None if failed >= self.max_attempts else self.seconds


@dataclass(frozen=True)
class NoRetry:
    """The first transient or unknown failure quarantines the key: for deterministic work."""

    def delay(self, failed: int, rand: Callable[[], float]) -> float | None:  # noqa: ARG002 - the protocol passes both to every policy
        return None
