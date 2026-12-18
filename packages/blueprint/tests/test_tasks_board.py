"""The tasks board page: ready beads are roots, a bead hangs under its open blockers, owner questions surface, cycles terminate."""

from __future__ import annotations

import json
import subprocess
import sys
from typing import TYPE_CHECKING

from blueprint.tasks_board import board
from hypothesis import given
from hypothesis import strategies as st

if TYPE_CHECKING:
    from types import ModuleType

_Bead = dict[str, object]


def _load() -> ModuleType:
    return board


def _bead(bead_id: str, *, blocked_by: tuple[str, ...] = (), **fields: object) -> _Bead:
    deps = [{"depends_on_id": b, "type": "blocks"} for b in blocked_by]
    base = {"id": bead_id, "title": f"title {bead_id}", "status": "open", "priority": 1, "issue_type": "task", "parent": "e-1"}
    return {**base, "dependencies": deps, **fields}


_EPIC: _Bead = {"id": "e-1", "title": "the epic", "status": "open", "priority": 1, "issue_type": "epic", "dependencies": ()}


def _page(*beads: _Bead) -> str:
    """The e-1 section only: the all-epics section repeats every bead."""
    page = str(_load().render([_EPIC, *beads], "e-1"))
    start = page.index('<section class="epic on" data-epic="e-1">')
    return page[start : page.index("</section>", start)]


def test_a_bead_without_open_blockers_is_ready_and_its_dependent_hangs_under_it() -> None:
    page = _page(_bead("a-1"), _bead("a-2", blocked_by=("a-1",)))
    assert page.count("READY NOW") == 1
    assert page.index('data-bead="a-1"') < page.index('data-bead="a-2"')
    assert "s-blocked" in page


def test_a_bead_with_two_blockers_is_expanded_once() -> None:
    page = _page(_bead("a-1"), _bead("a-2"), _bead("a-3", blocked_by=("a-1", "a-2")))
    assert page.count('data-bead="a-3"') == 1
    assert "a-3: shown above" in page


def test_a_closed_blocker_unlocks_its_dependent_and_closed_beads_are_collapsed() -> None:
    page = _page(_bead("a-1", status="closed", close_reason="done"), _bead("a-2", blocked_by=("a-1",)))
    assert page.count("READY NOW") == 1
    assert "<details><summary>Closed (1)</summary>" in page


def test_a_blocker_cycle_terminates_and_still_shows_both_beads() -> None:
    page = _page(_bead("a-1", blocked_by=("a-2",)), _bead("a-2", blocked_by=("a-1",)))
    assert 'data-bead="a-1"' in page
    assert 'data-bead="a-2"' in page


def test_owner_questions_by_title_description_or_label_show_in_the_owner_box() -> None:
    page = _page(
        _bead("a-1", title="Owner decision: pick one", notes="x\nowner decision pending: Denis"),
        _bead("a-2", labels=["needs-owner"]),
        _bead("a-3", description="blocked on an OWNER DECISION"),
        _bead("a-4"),
    )
    box = page[page.index("Needs the owner") : page.index("What opens up")]
    assert "(3)" in box
    assert "a-4" not in box
    assert "owner decision pending: Denis" in box


def test_the_default_epic_is_the_one_with_most_open_children() -> None:
    tool = _load()
    small = {**_EPIC, "id": "e-2"}
    issues = [_EPIC, small, _bead("a-1"), _bead("a-2"), _bead("b-1", parent="e-2")]
    assert tool.default_epic(issues) == "e-1"


def test_text_is_escaped() -> None:

    assert "<script>alert" not in _page(_bead("a-1", title="<script>alert(1)</script>"))


def test_help_exits_zero_and_changes_nothing() -> None:
    done = subprocess.run(
        [sys.executable, "-I", "-m", "blueprint.tasks_board", "--help"], capture_output=True, text=True, check=False, timeout=60
    )
    assert done.returncode == 0
    assert "usage" in done.stdout.lower()


def test_data_endpoint_serves_the_page_parts_and_caches_the_bd_call_for_its_ttl() -> None:
    tool = _load()
    calls: list[int] = []
    now = [100.0]

    def fake_bd() -> list[_Bead]:
        calls.append(1)
        return [_EPIC, _bead("a-1")]

    snap = tool.Snapshot(fake_bd, lambda: now[0], ttl=2.0)
    status, kind, body = tool.respond("/data", snap)
    assert (status, kind) == (200, "application/json")
    payload = json.loads(body)
    assert payload["chosen"] == "e-1"
    assert 'data-bead="a-1"' in payload["sections"]
    tool.respond("/data", snap)
    assert len(calls) == 1
    now[0] += 3.0
    tool.respond("/", snap)
    assert len(calls) == 2


def test_unknown_paths_are_not_found() -> None:
    tool = _load()
    assert tool.respond("/nope", tool.Snapshot(list, lambda: 0.0, ttl=2.0))[0] == 404


def test_the_board_has_ready_in_progress_blocked_and_the_last_ten_closed() -> None:
    closed = [_bead(f"c-{n}", status="closed", closed_at=f"2026-12-{n + 1:02d}") for n in range(12)]
    page = _page(_bead("a-1"), _bead("a-2", status="in_progress"), _bead("a-3", blocked_by=("a-1",)), *closed)
    board = page[page.index('class="cols"') :]
    assert "Ready (1)" in board
    assert "In progress (1)" in board
    assert "Blocked (1)" in board
    assert "Closed (last 10) (10)" in board
    assert "c-0<" not in board


def test_every_bead_carries_the_attributes_the_filters_read_and_all_epics_lists_beads_of_every_epic() -> None:
    tool = _load()
    other = {**_EPIC, "id": "e-2"}
    page = tool.render([_EPIC, other, _bead("a-1", labels=["x"], priority=2), _bead("b-1", parent="e-2")], "e-1")
    assert 'data-pri="2"' in page
    assert 'data-labels=" x "' in page
    assert '<option value="all"' in page
    all_section = page[page.index('data-epic="all"') :]
    assert 'data-bead="a-1"' in all_section
    assert 'data-bead="b-1"' in all_section


def test_the_epic_shows_left_as_open_plus_in_progress_and_done_as_closed_without_the_epic_itself() -> None:
    page = _page(_bead("a-1"), _bead("a-2", status="in_progress"), _bead("a-3", blocked_by=("a-1",)), _bead("a-4", status="closed"))
    assert "left: 3" in page
    assert "done: 1" in page
    assert '<progress value="1" max="4">' in page
    assert 'data-bead="e-1"' not in page


@given(first=st.integers(min_value=0, max_value=6), second=st.integers(min_value=0, max_value=6))
def test_the_default_epic_has_the_most_open_children_and_the_data_payload_names_an_epic(first: int, second: int) -> None:
    other = {**_EPIC, "id": "e-2"}
    issues = [
        _EPIC,
        other,
        *(_bead(f"a-{n}") for n in range(first)),
        *(_bead(f"b-{n}", parent="e-2") for n in range(second)),
    ]
    tool = _load()
    chosen = tool.default_epic(issues)
    if first == second == 0:
        assert chosen in {None, "e-1", "e-2"}
    else:
        assert chosen == ("e-1" if first >= second else "e-2")
    assert json.loads(tool.data_json(issues))["chosen"] in {"e-1", "e-2", "all"}
