"""The pure plan, one table of shapes: what a wanted list and a held list make."""

from __future__ import annotations

from dataclasses import replace

import pytest

from any_tracker import Close, Create, Held, Item, Policy, Reopen, Rewrite, Warn, fingerprint, line, plan
from any_tracker.plan import DONE, GONE


def item(key: str, title: str = "T", body: str = "b", *, owed: bool = True, acceptance: str = "ok") -> Item:
    return Item(key, title, body, ("kb",), owed, acceptance)


def held(
    key: str,
    task_id: str = "h-1",
    *,
    title: str = "T",
    body: str = "b",
    acceptance: str = "ok",
    closed: bool = False,
    touched: bool = False,
) -> Held:
    return Held(task_id, key, fingerprint(title, body, acceptance), closed, touched, "v")


def kinds(wanted: list[Item], have: list[Held], policy: Policy | None = None) -> list[str]:
    return [type(s).__name__ for s in plan(wanted, have, policy).steps]


def test_an_item_with_no_task_is_created() -> None:
    assert plan([item("a")], []).steps == (Create(item("a")),)


def test_a_current_task_needs_nothing() -> None:
    assert not plan([item("a")], [held("a")])


def test_a_changed_title_or_body_rewrites() -> None:
    assert kinds([item("a", title="New")], [held("a")]) == ["Rewrite"]
    assert kinds([item("a", body="new")], [held("a")]) == ["Rewrite"]


def test_a_changed_acceptance_rewrites() -> None:
    assert kinds([item("a", acceptance="new")], [held("a")]) == ["Rewrite"]
    assert not plan([item("a", acceptance="ok\r\n")], [held("a", acceptance=" ok")])


def test_a_task_written_with_the_old_constant_acceptance_is_rewritten_once() -> None:
    old = held("a", acceptance="The work this task names is done.")
    assert kinds([item("a")], [old]) == ["Rewrite"]
    assert not plan([item("a")], [held("a")])


def test_the_acceptance_is_part_of_the_fingerprint() -> None:
    assert fingerprint("T", "b", "x") != fingerprint("T", "b", "y")
    assert fingerprint("T", "b", " x\r\n") == fingerprint("T", "b", "x")


def test_the_text_compares_without_outer_blanks_or_line_ending_style() -> None:
    assert not plan([item("a", body="x\r\ny\n")], [held("a", body="x\ny")])


def test_a_task_whose_item_is_gone_closes_and_a_touched_one_says_why() -> None:
    [quiet] = plan([], [held("a")]).steps
    [busy] = plan([], [held("a", touched=True)]).steps
    assert isinstance(quiet, Close) and quiet.comment == ""
    assert isinstance(busy, Close) and busy.comment


def test_a_done_item_closes_its_task_refreshing_a_changed_text_first() -> None:
    [same] = plan([item("a", owed=False)], [held("a")]).steps
    [differs] = plan([item("a", "Fresh", owed=False)], [held("a")]).steps
    [no_text] = plan([Item("a", owed=False)], [held("a", title="Other")]).steps
    assert isinstance(same, Close) and same.refresh is None
    assert isinstance(differs, Close) and differs.refresh == item("a", "Fresh", owed=False)
    assert isinstance(no_text, Close) and no_text.refresh is None


def test_a_done_item_with_no_open_task_does_nothing() -> None:
    assert not plan([item("a", owed=False)], [])
    assert not plan([item("a", owed=False)], [held("a", closed=True)])


def test_a_closed_task_with_owed_work_warns_and_is_never_made_again() -> None:
    [step] = plan([item("a")], [held("a", closed=True)]).steps
    assert isinstance(step, Warn) and step.kind == "closed_owed" and step.ids == ("h-1",)


def test_a_task_the_sync_closed_is_reopened_when_owed_again_but_one_closed_otherwise_warns() -> None:
    for reason in (GONE, DONE, "work item gone", "work done"):  # the last two: closed by 0.1.0
        mine = replace(held("a", closed=True), close_reason=reason)
        assert kinds([item("a")], [mine]) == ["Reopen"]
    assert len(GONE) >= 20 and len(DONE) >= 20  # bd lints close reasons
    assert kinds([item("a")], [replace(held("a", closed=True), close_reason="done by hand")]) == ["Warn"]


def test_the_reopen_policy_reopens_one_closed_holder_and_warns_on_two() -> None:
    reopen = Policy(closed_owed="reopen")
    assert kinds([item("a")], [held("a", closed=True)], reopen) == ["Reopen"]
    assert kinds([item("a")], [held("a", "h-1", closed=True), held("a", "h-2", closed=True)], reopen) == ["Warn"]


def test_two_open_tasks_on_one_key_warn_and_nothing_is_guessed() -> None:
    [step] = plan([item("a", "Other")], [held("a", "h-2"), held("a", "h-1")]).steps
    assert isinstance(step, Warn) and step.kind == "duplicate_key" and step.ids == ("h-1", "h-2")
    assert kinds([], [held("a", "h-1"), held("a", "h-2")]) == ["Warn"]


def test_an_open_task_beside_a_closed_one_is_the_one() -> None:
    assert not plan([item("a")], [held("a", "h-1", closed=True), held("a", "h-2")])


def test_a_labelled_task_with_no_key_warns() -> None:
    [step] = plan([], [held("", "h-9")]).steps
    assert isinstance(step, Warn) and step.kind == "unkeyed"
    assert not plan([], [held("", "h-9", closed=True)])


def test_policy_create_false_and_absent_leave() -> None:
    assert not plan([item("a")], [], Policy(create=False))
    assert not plan([], [held("a")], Policy(absent="leave"))
    assert kinds([item("a", "New")], [held("a")], Policy(create=False, absent="leave")) == ["Rewrite"]


def test_two_wanted_items_on_one_key_raise() -> None:
    with pytest.raises(ValueError, match="share the key"):
        plan([item("a"), item("a", "Other")], [])


@pytest.mark.parametrize("bad", [lambda: Item(" "), lambda: Item("a", title=" "), lambda: Item("a", "T", acceptance=" \n")])
def test_an_item_without_a_key_or_an_owed_title_or_acceptance_is_refused(bad: object) -> None:
    with pytest.raises(ValueError, match="needs a"):
        bad()  # type: ignore[operator]


@pytest.mark.parametrize("owed", [True, False])
def test_an_item_with_a_title_but_no_acceptance_names_its_key(owed: bool) -> None:
    with pytest.raises(ValueError, match=r"acceptance.*'kb:a'"):
        Item("kb:a", "T", owed=owed)


def test_a_done_item_with_no_title_needs_no_acceptance() -> None:
    assert Item("a", owed=False).acceptance == ""


def test_a_done_item_equal_to_its_task_closes_without_a_refresh() -> None:
    [step] = plan([item("a", owed=False)], [held("a")]).steps
    assert isinstance(step, Close) and step.refresh is None


def test_text_cannot_move_between_the_parts_of_a_fingerprint() -> None:
    assert fingerprint("T", "x\ny", "z") != fingerprint("T", "x", "y\nz")
    assert fingerprint("a\nb", "", "c") != fingerprint("a", "b", "c")


def test_steps_come_in_key_order_whatever_the_input_order() -> None:
    wanted = [item("c"), item("a"), item("b")]
    assert [s.item.key for s in plan(wanted, []).steps if isinstance(s, Create)] == ["a", "b", "c"]
    assert plan(wanted, []) == plan(list(reversed(wanted)), [])


def test_a_log_line_names_the_verb_the_task_and_the_key() -> None:
    assert line(Create(item("a"))) == "create - a"
    assert line(Create(item("a")), "h-5") == "create h-5 a"
    assert line(Rewrite(held("a"), item("a"))) == "rewrite h-1 a"
    assert line(Reopen(held("a"), item("a"))) == "reopen h-1 a"
