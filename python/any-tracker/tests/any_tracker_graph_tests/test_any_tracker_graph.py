from __future__ import annotations

from typing import Literal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from any_tracker import Create, Held, Item, board, order, plan, reaches
from any_tracker.graph_testing import FakeGraph, GraphRig, graph_contract
from any_tracker.testing import FakeDispatch, FakeTracker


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
    assert [s.item.key for s in plan(wanted, []).steps if isinstance(s, Create)] == ["z-parent", "a-child"]


def held(key: str, *, status: Literal["open", "in_progress", "closed"] = "open", blocked: tuple[str, ...] = (), parked: str = "") -> Held:
    return Held(key, key, "", closed=status == "closed", status=status, blocked_by=blocked, parked=parked)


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


@given(st.permutations(list("abcdefg")))
def test_order_puts_every_need_before_the_item_that_names_it_whatever_the_input_order(names: list[str]) -> None:
    chain = {n: item(n, "", *([names[i - 1]] if i else [])) for i, n in enumerate(names)}
    placed = [i.key for i in order(list(reversed(list(chain.values()))))]
    assert placed == names
    assert sorted(placed) == sorted(chain)


@given(st.lists(st.sampled_from("abcd"), min_size=1, max_size=6, unique=True))
def test_reaches_follows_a_chain_of_needs_exactly_as_far_as_it_goes(chain: list[str]) -> None:
    needs: dict[str, tuple[str, ...]] = {n: (chain[i + 1],) for i, n in enumerate(chain[:-1])}
    assert reaches(needs, chain[0], chain[-1])
    assert reaches(needs, chain[-1], chain[0]) == (len(chain) == 1)
