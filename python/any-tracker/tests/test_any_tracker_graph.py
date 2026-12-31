from __future__ import annotations

import pytest

from any_tracker import Held, Item, board, order, plan
from any_tracker.testing import FakeDispatch, FakeGraph, FakeTracker, GraphRig, graph_contract


def test_the_fake_meets_the_graph_contract() -> None:
    def make() -> GraphRig:
        tracker = FakeTracker()
        dispatch = FakeDispatch(tracker)
        return GraphRig(tracker, dispatch, dispatch, FakeGraph(tracker), "task", ("me", "them"), dispatch.expire)

    graph_contract(make)


def item(key: str, parent: str = "", *needs: str) -> Item:
    return Item(key, key, "", (), acceptance="holds", parent=parent, needs=needs)


def test_order_puts_parents_and_needs_first_and_refuses_cycles_and_unknown_names() -> None:
    items = [item("c", "p", "b"), item("b", "p", "a"), item("a", "p"), item("p")]
    assert [i.key for i in order(items)] == ["p", "a", "b", "c"]
    with pytest.raises(ValueError, match="cycle"):
        order([item("a", "", "b"), item("b", "", "a")])
    with pytest.raises(ValueError, match="neither wanted nor held"):
        order([item("a", "", "zzz")])
    assert [i.key for i in order([item("a", "", "zzz")], known={"zzz"})] == ["a"]


def test_an_item_cannot_need_itself_or_repeat_a_need() -> None:
    with pytest.raises(ValueError, match="itself"):
        item("a", "", "a")
    with pytest.raises(ValueError, match="twice"):
        item("a", "", "b", "b")


def test_a_plan_creates_a_parent_before_its_children_whatever_the_key_order() -> None:
    wanted = [item("a-child", "z-parent"), item("z-parent")]
    assert [s.item.key for s in plan(wanted, []).steps] == ["z-parent", "a-child"]  # type: ignore[attr-defined]


def held(key: str, *, status: str = "open", blocked: tuple[str, ...] = (), parked: str = "", lapsed: bool = False) -> Held:
    return Held(key, key, "", closed=status == "closed", status=status, blocked_by=blocked, parked=parked, lapsed=lapsed)  # type: ignore[arg-type]


def test_a_task_waiting_through_a_chain_on_a_parked_one_is_stuck_not_waiting() -> None:
    state = board(
        [
            held("a", parked="red"),
            held("b", blocked=("a",)),
            held("c", blocked=("b",)),
            held("d", blocked=("e",)),
            held("e", status="in_progress"),
        ]
    )
    assert [h.key for h in state.stuck] == ["b", "c"]
    assert [h.key for h in state.waiting] == ["d"]
    assert [h.key for h in state.running] == ["e"]
    assert not state.stalled
    assert not state.finished


def test_a_need_that_is_not_a_child_keeps_a_task_stuck() -> None:
    assert [h.key for h in board([held("b", blocked=("gone",))]).stuck] == ["b"]


def test_nothing_open_is_finished_and_an_empty_feature_too() -> None:
    assert board([held("a", status="closed")]).finished
    assert board([]).finished
