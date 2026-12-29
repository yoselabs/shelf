from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

_MAX_EXPONENT = 63


def backoff(base: float, cap: float, attempt: int, rand: Callable[[], float], jitter: float = 0.2) -> float:
    raw = min(base * 2 ** min(max(attempt, 0), _MAX_EXPONENT), cap)
    return raw * (1 - jitter + 2 * jitter * rand())
