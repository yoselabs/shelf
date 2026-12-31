from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["first_failing"]


def first_failing(count: int, fails: Callable[[int], bool]) -> int:
    if count < 1:
        msg = "nothing to search"
        raise ValueError(msg)
    low, high = 0, count - 1
    while low < high:
        middle = (low + high) // 2
        if fails(middle):
            high = middle
        else:
            low = middle + 1
    return low
