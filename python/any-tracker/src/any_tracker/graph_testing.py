from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from any_tracker.apply import apply
from any_tracker.graph import board, reaches
from any_tracker.model import Claim, Item
from any_tracker.plan import plan
from any_tracker.testing import FakeTracker, check, expect, refused
from any_tracker.tracker import cycle, failed, stale

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from any_tracker.model import Held
    from any_tracker.tracker import Dispatch, Graph, Tracker


class FakeGraph:
    def __init__(self, tracker: FakeTracker) -> None:
        self.tracker = tracker

    def children(self, parent_key: str, /) -> Sequence[Held]:
        return sorted((self.tracker.snapshot(t) for t in self.tracker.tasks.values() if t.parent == parent_key), key=lambda h: h.key)

    def add_need(self, task: Held, on: Held, /) -> Held:
        t, other = self.tracker.tasks[task.id], self.tracker.tasks[on.id]
        if t.parent != other.parent:
            msg = f"{t.key!r} and {other.key!r} have different parents"
            raise failed(msg)
        if other.key in t.needs:
            return self.tracker.snapshot(t)
        needs = {x.key: x.needs for x in self.tracker.tasks.values()}
        if reaches(needs, other.key, t.key) or other.key == t.key:
            msg = f"{t.key!r} needing {other.key!r} would close a cycle"
            raise cycle(msg)
        t.needs = (*t.needs, other.key)
        return self.tracker.snapshot(t)

    def drop_need(self, task: Held, on: Held, /) -> Held:
        t = self.tracker.tasks[task.id]
        t.needs = tuple(k for k in t.needs if k != self.tracker.tasks[on.id].key)
        return self.tracker.snapshot(t)

    def unpark(self, task: Held, /) -> Held:
        t = self.tracker.tasks[task.id]
        if not t.parked:
            msg = f"{task.id} is not parked"
            raise stale(msg)
        t.parked = ""
        return self.tracker.snapshot(t)


@dataclass(frozen=True)
class GraphRig:
    tracker: Tracker
    dispatch: Dispatch
    rival: Dispatch
    graph: Graph
    label: str
    holders: tuple[str, str]
    expire: Callable[[str], None] | None


def _child(label: str, name: str, *needs: str) -> Item:
    return Item(f"f:1/{name}", name, "", (label,), acceptance=f"{name} holds", parent="f:1", needs=tuple(f"f:1/{n}" for n in needs))


def _items(label: str) -> list[Item]:
    feature = Item("f:1", "Feature", "", ("feature",), acceptance="the feature holds")
    return [feature, _child(label, "a"), _child(label, "b", "a"), _child(label, "c", "a"), _child(label, "d", "b", "c")]


def _tree(rig: GraphRig) -> dict[str, Held]:
    apply(rig.tracker, plan(_items(rig.label), []))
    return _listed(rig)


def _listed(rig: GraphRig) -> dict[str, Held]:
    return {h.key.split("/")[1]: h for h in rig.graph.children("f:1")}


def _merge(rig: GraphRig, task: Held) -> None:
    rig.dispatch.close_claimed(rig.dispatch.claim(task, rig.holders[0]), "merged into the feature branch")


def graph_contract(make: Callable[[], GraphRig]) -> None:
    graph_shape_contract(make)
    graph_claim_contract(make)
    graph_park_contract(make)
    graph_unpark_contract(make)
    graph_finish_contract(make)


def graph_shape_contract(make: Callable[[], GraphRig]) -> None:
    rig = make()
    t, d, g, label = rig.tracker, rig.dispatch, rig.graph, rig.label
    kids = _tree(rig)
    expect(sorted(kids), ["a", "b", "c", "d"], "children of the feature")
    expect(kids["d"].blocked_by, ("f:1/b", "f:1/c"), "d waits on b and c")
    expect((kids["d"].parent, kids["b"].needs, kids["a"].status), ("f:1", ("f:1/a",), "open"), "parent, needs and status are read back")
    expect([h.key for h in d.ready(label)], ["f:1/a"], "only the unblocked task is ready")
    expect([h.key for h in board(g.children("f:1")).claimable], ["f:1/a"], "the board agrees with ready")
    check(not plan(_items(label), [*t.list(label), *t.list("feature")]), "not settled after creating the tree")
    refused("failed", lambda: t.create(_child(label, "e", "nope")))
    refused("cycle", lambda: g.add_need(kids["a"], kids["d"]))
    expect(g.add_need(kids["b"], kids["a"]).needs, ("f:1/a",), "adding a need twice is a no-op")


def graph_claim_contract(make: Callable[[], GraphRig]) -> None:
    rig = make()
    d, g, label = rig.dispatch, rig.graph, rig.label
    kids = _tree(rig)
    claim = d.claim(kids["a"], rig.holders[0])
    expect([h.key for h in board(g.children("f:1")).running], ["f:1/a"], "a claimed task runs")
    expect(list(d.ready(label)), [], "nothing is ready while the only free task runs")
    d.renew(claim)
    d.close_claimed(claim, "merged into the feature branch")
    expect(sorted(h.key for h in d.ready(label)), ["f:1/b", "f:1/c"], "closing a makes b and c ready")


def _parked_b(rig: GraphRig) -> tuple[dict[str, Held], Held, Claim]:
    kids = _tree(rig)
    _merge(rig, kids["a"])
    failing = rig.dispatch.claim(kids["b"], rig.holders[0])
    return kids, rig.dispatch.park(failing, "tests would not pass"), failing


def graph_park_contract(make: Callable[[], GraphRig]) -> None:
    rig = make()
    d, other, g, label = rig.dispatch, rig.rival, rig.graph, rig.label
    kids, parked, failing = _parked_b(rig)
    expect((parked.parked, parked.holder), ("tests would not pass", ""), "the reason is kept and the claim is gone")
    refused("stale", lambda: d.renew(failing))
    expect([h.key for h in d.ready(label)], ["f:1/c"], "a parked task is not ready")
    refused("stale", lambda: other.claim(parked, rig.holders[1]))
    _merge(rig, kids["c"])
    state = board(g.children("f:1"))
    expect(
        ([h.key for h in state.stuck], [h.key for h in state.parked], state.stalled),
        (["f:1/d"], ["f:1/b"], True),
        "only d waits on the failure",
    )


def graph_unpark_contract(make: Callable[[], GraphRig]) -> None:
    rig = make()
    _, parked, _ = _parked_b(rig)
    again = rig.graph.unpark(parked)
    refused("stale", lambda: rig.graph.unpark(parked))
    expect(([h.key for h in rig.dispatch.ready(rig.label)], again.parked), (["f:1/b", "f:1/c"], ""), "an unparked task is ready again")


def graph_finish_contract(make: Callable[[], GraphRig]) -> None:
    rig = make()
    d, other, g, label = rig.dispatch, rig.rival, rig.graph, rig.label
    kids = _tree(rig)
    for name in ("a", "b", "c"):
        _merge(rig, kids[name])
    expect([h.key for h in d.ready(label)], ["f:1/d"], "d is ready once b and c are closed")
    last = d.claim(kids["d"], rig.holders[0])
    if rig.expire is None:
        return
    rig.expire(last.id)
    expect([h.key for h in board(g.children("f:1")).claimable], ["f:1/d"], "a lapsed lease counts as claimable after a kill")
    won = other.claim(kids["d"], rig.holders[1])
    other.close_claimed(won, "merged into the feature branch by another holder")
    check(board(g.children("f:1")).finished, "the feature is finished when every child is closed")
