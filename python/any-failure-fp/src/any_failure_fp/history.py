from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence


@dataclass(frozen=True)
class Event:
    key: str
    fp: str
    t: float
    kind: str = ""


@dataclass(frozen=True)
class Trip:
    fp: str
    keys: tuple[str, ...]
    t: float


def trip(
    history: Sequence[Event],
    key: str,
    fp: str,
    now: float,
    *,
    window_s: float,
    min_keys: int,
    count: Callable[[Event], bool] | None = None,
) -> Trip | None:
    cut = now - window_s
    keys = {key}
    for e in history:
        if e.fp == fp and e.t >= cut and (count is None or count(e)):
            keys.add(e.key)
    if len(keys) < min_keys:
        return None
    return Trip(fp, tuple(sorted(keys)), now)


def streak(history: Sequence[Event], key: str, fp: str, stop: Callable[[Event], bool]) -> int:
    same = 1
    for e in reversed([e for e in history if e.key == key]):
        if stop(e):
            break
        if e.fp == fp:
            same += 1
    return same


def seen_within(history: Sequence[Event], key: str, kind: str, fp: str, *, now: float, window_s: float) -> bool:
    cut = now - window_s
    return any(e.key == key and e.kind == kind and e.fp == fp and e.t >= cut for e in history)
