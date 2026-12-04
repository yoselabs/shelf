"""The pure plan: wanted items and held tasks in, steps out. No I/O, no clock, no live client; the same input gives the same plan."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from collections.abc import Sequence

    from any_tracker.model import Held, Item

WarnKind = Literal["duplicate_key", "closed_owed", "unkeyed"]
GONE = "closed by sync: its work item is gone"  # bd lints close reasons (20 characters minimum); these say who closed and why
DONE = "closed by sync: its work is done"
OWN_CLOSE_REASONS = (GONE, DONE, "work item gone", "work done")  # the last two are what 0.1.0 wrote; its closes still count as ours
GONE_NOTE = "Closed by the sync: its work item is gone. The task was claimed or touched, so this says why."


@dataclass(frozen=True)
class Policy:
    """``create`` False never makes a task (one a person opens). ``absent`` says what a held key no item names does: ``close`` it
    or ``leave`` it. ``closed_owed``: a closed task whose work is owed is a ``warn``, or ``reopen``ed (one closed holder only)."""

    create: bool = True
    absent: Literal["close", "leave"] = "close"
    closed_owed: Literal["warn", "reopen"] = "warn"


@dataclass(frozen=True)
class Create:
    item: Item


@dataclass(frozen=True)
class Rewrite:
    held: Held
    item: Item


@dataclass(frozen=True)
class Close:
    """``refresh`` is the text to write first; ``comment`` is posted before closing, when not empty."""

    held: Held
    reason: str
    refresh: Item | None = None
    comment: str = ""


@dataclass(frozen=True)
class Reopen:
    held: Held
    item: Item


@dataclass(frozen=True)
class Warn:
    """A disagreement no write can settle; a person decides. Nothing is written for it."""

    kind: WarnKind
    key: str
    ids: tuple[str, ...]
    text: str


Step = Create | Rewrite | Close | Reopen | Warn


def key_of(step: Step) -> str:
    return step.item.key if isinstance(step, Create) else step.key if isinstance(step, Warn) else step.held.key


def line(step: Step, task_id: str = "") -> str:
    """One log line: the verb, the task's id (``-`` before it exists) and the work item's key."""
    if isinstance(step, Warn):
        return f"warn {','.join(step.ids) or '-'} {step.key} {step.kind}: {step.text}"
    verb = type(step).__name__.lower()
    return f"{verb} {task_id or (step.held.id if not isinstance(step, Create) else '-')} {key_of(step)}"


@dataclass(frozen=True)
class Plan:
    steps: tuple[Step, ...] = field(default_factory=tuple)

    @property
    def writes(self) -> tuple[Step, ...]:
        return tuple(s for s in self.steps if not isinstance(s, Warn))

    @property
    def warnings(self) -> tuple[Warn, ...]:
        return tuple(s for s in self.steps if isinstance(s, Warn))

    def __bool__(self) -> bool:
        return bool(self.steps)


def plan(wanted: Sequence[Item], held: Sequence[Held], policy: Policy | None = None) -> Plan:
    """One task per key, its text current. A duplicate key (in ``wanted``) raises ValueError; a key held twice open is a warning,
    never a guess. Steps come in key order."""
    policy = policy or Policy()
    items: dict[str, Item] = {}
    for item in wanted:
        if item.key in items:
            msg = f"two wanted items share the key {item.key!r}"
            raise ValueError(msg)
        items[item.key] = item
    by_key: dict[str, list[Held]] = {}
    for h in held:
        by_key.setdefault(h.key, []).append(h)
    steps: list[Step] = []
    for key in sorted(items.keys() | by_key.keys()):
        holders = sorted(by_key.get(key, []), key=lambda h: h.id)
        steps += _for_key(key, items.get(key), holders, policy)
    return Plan(tuple(steps))


def _for_key(key: str, item: Item | None, holders: list[Held], policy: Policy) -> list[Step]:
    live = [h for h in holders if not h.closed]
    if not key:
        return [Warn("unkeyed", "", (h.id,), "a task carries the label but holds no key") for h in live]
    if len(live) > 1:
        return [Warn("duplicate_key", key, tuple(h.id for h in live), "more than one open task holds this key")]
    mine = live[0] if live else None
    if item is None:
        return _gone(mine, policy)
    if not item.owed:
        return _done(item, mine)
    if mine is not None:
        return [Rewrite(mine, item)] if mine.fingerprint != item.fingerprint else []
    return _absent(item, [h for h in holders if h.closed], policy)


def _gone(mine: Held | None, policy: Policy) -> list[Step]:
    if mine is None or policy.absent == "leave":
        return []
    return [Close(mine, GONE, comment=GONE_NOTE if mine.touched else "")]


def _done(item: Item, mine: Held | None) -> list[Step]:
    if mine is None:
        return []
    refresh = item if item.title.strip() and item.fingerprint != mine.fingerprint else None
    return [Close(mine, DONE, refresh)]


def _absent(item: Item, shut: list[Held], policy: Policy) -> list[Step]:
    """No open task holds an owed item's key. A task this plan's own close shut is set back to work; one closed any other way is a
    warning (or a reopen, when the policy says so)."""
    if not shut:
        return [Create(item)] if policy.create else []
    own_close = len(shut) == 1 and shut[0].close_reason in OWN_CLOSE_REASONS  # the sync closed it; its work came back
    if own_close or (policy.closed_owed == "reopen" and len(shut) == 1):
        return [Reopen(shut[0], item)]
    return [Warn("closed_owed", item.key, tuple(h.id for h in shut), "a closed task holds this key but its work is still owed")]
