from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from any_tracker.model import Held, Item


@dataclass(frozen=True)
class Board:
    """The children of one parent, sorted by what can happen to each next. Pure: built from reads, never from a tracker's own `ready`."""

    claimable: tuple[Held, ...] = ()
    running: tuple[Held, ...] = ()
    parked: tuple[Held, ...] = ()
    waiting: tuple[Held, ...] = ()
    stuck: tuple[Held, ...] = ()
    done: tuple[Held, ...] = ()

    @property
    def finished(self) -> bool:
        return not (self.claimable or self.running or self.parked or self.waiting or self.stuck)

    @property
    def stalled(self) -> bool:
        """Open work remains and nothing can move it: no one runs, nothing is claimable, a person must act on a parked task."""
        return not (self.claimable or self.running) and not self.finished


def board(children: Iterable[Held]) -> Board:
    """`waiting` waits on tasks that will finish by themselves; `stuck` waits, through any chain of needs, on a parked task."""
    kids = {h.key: h for h in children}
    memo: dict[str, bool] = {}

    def blocked_for_good(h: Held, seen: frozenset[str]) -> bool:
        if h.key in memo:
            return memo[h.key]
        found = False
        for need in h.blocked_by:
            dep = kids.get(need)
            if dep is None or dep.parked or (need not in seen and blocked_for_good(dep, seen | {h.key})):
                found = True
                break
        memo[h.key] = found
        return found

    claimable, running, parked, waiting, stuck, done = ([] for _ in range(6))
    for h in sorted(kids.values(), key=lambda t: t.key):
        if h.status == "closed":
            done.append(h)
        elif h.parked:
            parked.append(h)
        elif h.blocked_by:
            (stuck if blocked_for_good(h, frozenset()) else waiting).append(h)
        elif h.status == "in_progress" and not h.lapsed:
            running.append(h)
        else:
            claimable.append(h)
    return Board(*(tuple(x) for x in (claimable, running, parked, waiting, stuck, done)))


def order(items: Sequence[Item], known: Iterable[str] = ()) -> tuple[Item, ...]:
    """Items so that every parent and need comes before the item that names it (by key among ties); `known` keys already exist.

    Raises ValueError for a name that is neither an item nor known, and for a cycle.
    """
    by_key = {i.key: i for i in items}
    outside = set(known)
    for item in items:
        for name in (item.parent, *item.needs):
            if name and name not in by_key and name not in outside:
                msg = f"{item.key!r} names {name!r}, which is neither wanted nor held"
                raise ValueError(msg)
    placed: list[Item] = []
    seen: set[str] = set()
    pending = dict(sorted(by_key.items()))
    while pending:
        ready = [k for k, i in pending.items() if all(n in seen or n in outside for n in (i.parent, *i.needs) if n)]
        if not ready:
            msg = f"a cycle among {sorted(pending)}"
            raise ValueError(msg)
        key = ready[0]
        placed.append(pending.pop(key))
        seen.add(key)
    return tuple(placed)


def reaches(needs: dict[str, tuple[str, ...]], start: str, target: str) -> bool:
    """True when `target` is reachable from `start` by following needs: `add_need(task, on)` closes a cycle when `reaches(needs, on, task)`."""
    stack, seen = [start], set()
    while stack:
        key = stack.pop()
        if key == target:
            return True
        if key not in seen:
            seen.add(key)
            stack.extend(needs.get(key, ()))
    return False
