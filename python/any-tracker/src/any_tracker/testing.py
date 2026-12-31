from __future__ import annotations

import json
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from any_tracker.apply import ApplyError, apply
from any_tracker.model import Claim, Held, Item, Revision, fingerprint
from any_tracker.plan import Close, plan
from any_tracker.tracker import Dispatch, Tracker, TrackerError, failed, key_held, stale

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from any_tracker.plan import Plan


@dataclass
class _Task:
    id: str
    key: str
    title: str
    body: str
    labels: tuple[str, ...]
    acceptance: str = ""
    closed: bool = False
    holder: str = ""
    comments: int = 0
    reason: str = ""
    notes: int = 0
    parent: str = ""
    needs: tuple[str, ...] = ()
    parked: str = ""


class FakeTracker:
    def __init__(self) -> None:
        self.tasks: dict[str, _Task] = {}
        self._past: dict[str, list[Revision]] = {}
        self.lapsed: set[str] = set()

    def snapshot(self, t: _Task) -> Held:
        status = "closed" if t.closed else "in_progress" if t.holder else "open"
        touched = bool(t.holder) or t.comments > 0
        return Held(
            t.id,
            t.key,
            fingerprint(t.title, t.body, t.acceptance),
            closed=t.closed,
            touched=touched,
            version=json.dumps([status, t.holder]),
            close_reason=t.reason,
            status=status,
            parent=t.parent,
            needs=tuple(sorted(t.needs)),
            blocked_by=tuple(sorted(k for k in t.needs if not self._by_key(k).closed)),
            holder=t.holder,
            lapsed=bool(t.holder) and t.id in self.lapsed,
            parked=t.parked,
        )

    def _by_key(self, key: str) -> _Task:
        return next(t for t in self.tasks.values() if t.key == key)

    def _task(self, held: Held) -> _Task:
        t = self.tasks[held.id]
        if self.snapshot(t).version != held.version:
            msg = f"{held.id} changed since it was read"
            raise stale(msg)
        return t

    def _note(self, t: _Task) -> None:
        r = Revision(str(len(self._past[t.id])), t.title, t.body, t.closed, t.acceptance)
        if not self._past[t.id] or self._past[t.id][-1] != replace(r, at=self._past[t.id][-1].at):
            self._past[t.id].append(r)

    def list(self, label: str, /) -> Sequence[Held]:
        return [self.snapshot(t) for t in self.tasks.values() if label in t.labels]

    def create(self, item: Item, /) -> str:
        if holders := sorted(t.id for t in self.tasks.values() if t.key == item.key):
            msg = f"{item.key!r} is held by {', '.join(holders)}"
            raise key_held(msg, tuple(holders))
        self._check_names(item)
        task_id = f"fake-{len(self.tasks) + 1}"
        self.tasks[task_id] = _Task(
            task_id, item.key, item.title, item.body, item.labels, item.acceptance, parent=item.parent, needs=item.needs
        )
        self._past[task_id] = []
        self._note(self.tasks[task_id])
        return task_id

    def _check_names(self, item: Item) -> None:
        keys = {t.key: t for t in self.tasks.values()}
        for name in (item.parent, *item.needs):
            if name and name not in keys:
                msg = f"{item.key!r} names {name!r}, which no task holds"
                raise failed(msg)
        if any(keys[n].parent != item.parent for n in item.needs):
            msg = f"{item.key!r} needs a task outside its parent {item.parent!r}"
            raise failed(msg)

    def update(self, held: Held, item: Item, /) -> Held:
        t = self._task(held)
        t.title, t.body, t.acceptance = item.title, item.body, item.acceptance
        self._note(t)
        return replace(held, fingerprint=item.fingerprint)

    def close(self, held: Held, reason: str, /) -> Held:
        t = self._task(held)
        t.closed, t.reason = True, reason
        self._note(t)
        return self.snapshot(t)

    def reopen(self, held: Held, /) -> Held:
        t = self._task(held)
        if not t.closed:
            msg = f"{held.id} is not closed"
            raise stale(msg)
        t.closed, t.reason = False, ""
        self._note(t)
        return self.snapshot(t)

    def comment(self, held: Held, _text: str, /) -> None:
        self._task(held).notes += 1

    def history(self, held: Held, /) -> Sequence[Revision]:
        return list(self._past[held.id])

    def claim(self, task_id: str, who: str = "someone") -> None:
        self.tasks[task_id].holder = who

    def note(self, task_id: str) -> None:
        self.tasks[task_id].comments += 1


class FakeDispatch:
    def __init__(self, tracker: FakeTracker) -> None:
        self.tracker = tracker
        self.down = False
        self.rank: dict[str, int] = {}

    def expire(self, task_id: str) -> None:
        self.tracker.lapsed.add(task_id)

    def ready(self, label: str, /) -> Sequence[Held]:
        if self.down:
            msg = "the tracker could not be read"
            raise failed(msg)
        shots = [self.tracker.snapshot(t) for t in self.tracker.tasks.values() if label in t.labels and not t.closed and not t.holder]
        return sorted((h for h in shots if not h.blocked_by and not h.parked), key=lambda h: (self.rank.get(h.key, 0), h.key))

    def claim(self, task: Held, holder: str, /) -> Claim:
        t = self.tracker.tasks[task.id]
        if t.holder and t.id in self.tracker.lapsed:
            t.holder = ""
        if t.closed or t.holder or t.parked or self.tracker.snapshot(t).blocked_by:
            msg = f"{task.id} is not free to claim"
            raise stale(msg)
        t.holder = holder
        self.tracker.lapsed.discard(t.id)
        return Claim(t.id, holder)

    def renew(self, claim: Claim, /) -> None:
        self._task_for(claim)
        self.tracker.lapsed.discard(claim.id)

    def release(self, claim: Claim, /) -> None:
        self._task_for(claim).holder = ""

    def close_claimed(self, claim: Claim, reason: str, /) -> Held:
        t = self._task_for(claim)
        t.closed, t.reason = True, reason
        return self.tracker.snapshot(t)

    def park(self, claim: Claim, reason: str, /) -> Held:
        t = self._task_for(claim)
        t.parked, t.holder = reason or "parked", ""
        return self.tracker.snapshot(t)

    def _task_for(self, claim: Claim) -> _Task:
        t = self.tracker.tasks[claim.id]
        if t.closed or t.holder != claim.holder:
            msg = f"{claim.id} is no longer held by {claim.holder}"
            raise stale(msg)
        return t


@dataclass(frozen=True)
class DispatchRig:
    tracker: Tracker
    dispatch: Dispatch
    rival: Dispatch
    label: str
    holders: tuple[str, str]
    expire: Callable[[str], None]
    go_dark: Callable[[], None]


@dataclass(frozen=True)
class Rig:
    tracker: Tracker
    label: str
    claim: Callable[[str], None]
    note: Callable[[str], None]


def fail(text: str) -> None:
    raise AssertionError(text)


def expect(actual: object, expected: object, what: str) -> None:
    if actual != expected:
        fail(f"{what}: expected {expected!r}, got {actual!r}")


def check(condition: object, what: str) -> None:
    if not condition:
        fail(what)


def refused(kind: str, call: Callable[[], object]) -> None:
    try:
        call()
    except TrackerError as error:
        expect(error.kind, kind, "the refusal")
    else:
        fail(f"expected TrackerError({kind!r})")


def tracker_contract(make: Callable[[], Rig]) -> None:
    rig = make()
    t, label = rig.tracker, rig.label
    items = [
        Item("k:a", "Alpha", "body a\n\nsecond paragraph", (label,), acceptance="alpha holds"),
        Item("k:b", "Beta", "", (label,), acceptance="beta holds"),
    ]
    first = plan(items, t.list(label))
    expect([type(s).__name__ for s in first.steps], ["Create", "Create"], "first plan")
    apply(t, first)
    held = t.list(label)
    expect(sorted(h.key for h in held), ["k:a", "k:b"], "listed keys")
    check(not plan(items, held), "the plan after applying is not empty (a fixed point)")

    a = next(h for h in held if h.key == "k:a")
    refused("key_held", lambda: t.create(Item("k:a", "Again", "", (label,), acceptance="again")))
    expect(len(t.list(label)), 2, "a refused create leaves no second task")

    changed = [Item("k:a", "Alpha 2", "new body", (label,), acceptance="alpha 2 holds"), items[1]]
    again = plan(changed, held)
    expect([type(s).__name__ for s in again.steps], ["Rewrite"], "plan after an edit")
    rig.claim(a.id)
    refused("stale", lambda: apply_one(t, again))
    expect(next(h for h in t.list(label) if h.key == "k:a").fingerprint, a.fingerprint, "a stale write wrote nothing")
    fresh = t.list(label)
    check(next(h for h in fresh if h.key == "k:a").touched, "a claimed task is not touched")
    apply(t, plan(changed, fresh))
    check(not plan(changed, t.list(label)), "not settled after the rewrite on a fresh read")

    rig.claim(next(h for h in fresh if h.key == "k:b").id)
    claimed = t.list(label)
    gone = plan([changed[0]], claimed)
    expect([type(s).__name__ for s in gone.steps], ["Close"], "a task whose item is gone closes")
    shut = gone.steps[0]
    check(isinstance(shut, Close) and shut.comment, "a claimed task closes with a comment saying why")
    apply(t, gone)
    closed = t.list(label)
    expect(sorted(h.key for h in closed if h.closed), ["k:b"], "a claimed task is done and gone")
    check(not plan([changed[0]], closed), "not settled after the close")

    back = plan([changed[0], items[1]], closed)
    expect([type(s).__name__ for s in back.steps], ["Reopen"], "a task the sync closed, owed again, is set back to work")
    apply(t, back)
    check(not next(h for h in t.list(label) if h.key == "k:b").closed, "not reopened")
    check(not plan([changed[0], items[1]], t.list(label)), "not settled after the reopen")
    refused("stale", lambda: t.reopen(next(h for h in t.list(label) if h.key == "k:b")))

    rig.note(next(h for h in t.list(label) if h.key == "k:b").id)
    check(next(h for h in t.list(label) if h.key == "k:b").touched, "a comment does not touch")
    texts = [(r.title, r.body, r.acceptance) for r in t.history(next(h for h in t.list(label) if h.key == "k:a"))]
    expect(
        texts,
        [("Alpha", "body a\n\nsecond paragraph", "alpha holds"), ("Alpha 2", "new body", "alpha 2 holds")],
        "history keeps each text once",
    )

    reworded = [replace(changed[0], acceptance="alpha 3 holds"), changed[1]]
    expect([type(s).__name__ for s in plan(reworded, t.list(label)).steps], ["Rewrite"], "plan after an acceptance-only edit")
    apply(t, plan(reworded, t.list(label)))
    check(not plan(reworded, t.list(label)), "not settled after an acceptance-only rewrite")


def dispatch_contract(make: Callable[[], DispatchRig]) -> None:
    rig = make()
    t, d, other, label = rig.tracker, rig.dispatch, rig.rival, rig.label
    mine, theirs = rig.holders
    expect(list(d.ready(label)), [], "no ready task is an empty answer, not an error")
    for key, title in (("k:a", "Alpha"), ("k:b", "Beta")):
        t.create(Item(key, title, "", (label,), acceptance=f"{title} holds"))
    expect(sorted(h.key for h in d.ready(label)), ["k:a", "k:b"], "both open tasks are ready")
    a, b = sorted(d.ready(label), key=lambda h: h.key)

    claim = d.claim(a, mine)
    expect(sorted(h.key for h in d.ready(label)), ["k:b"], "a claimed task is no longer ready")
    refused("stale", lambda: other.claim(a, theirs))
    d.renew(claim)

    rig.expire(a.id)
    won = other.claim(a, theirs)
    refused("stale", lambda: d.renew(claim))
    refused("stale", lambda: d.close_claimed(claim, "done by the old holder"))
    refused("stale", lambda: d.release(claim))
    check(not next(h for h in t.list(label) if h.id == a.id).closed, "a stale close closed the task")
    other.renew(won)
    check(other.close_claimed(won, "done by the new holder").closed, "the live claim did not close the task")
    refused("stale", lambda: other.close_claimed(won, "again"))

    d.release(d.claim(b, mine))
    expect([h.key for h in d.ready(label)], ["k:b"], "a released task is ready again")

    rig.go_dark()
    refused("failed", lambda: d.ready(label))


def apply_one(tracker: Tracker, p: Plan) -> None:
    try:
        apply(tracker, p)
    except ApplyError as error:
        raise error.cause from error
