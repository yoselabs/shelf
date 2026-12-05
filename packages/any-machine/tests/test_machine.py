"""A machine moves only along its table, says why it did not, and writes through a compare-and-swap."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from enum import StrEnum

import pytest
from hypothesis import given
from hypothesis import strategies as st

from any_machine import BarCause, Barred, Cell, Machine, MachineError, Raced, Shifted
from any_machine.testing import check_machine


class Lamp(StrEnum):
    OFF = "off"
    ON = "on"
    BROKEN = "broken"


class Press(StrEnum):
    TOGGLE = "toggle"
    SMASH = "smash"


LAMP = Machine(
    {(Lamp.OFF, Press.TOGGLE): Lamp.ON, (Lamp.ON, Press.TOGGLE): Lamp.OFF, (Lamp.ON, Press.SMASH): Lamp.BROKEN},
    initial=Lamp.OFF,
    terminal=frozenset({Lamp.BROKEN}),
)


def test_a_declared_move_shifts_and_an_undeclared_one_is_barred_with_its_cause() -> None:
    assert LAMP.transition(Lamp.OFF, Press.TOGGLE) == Shifted(Lamp.OFF, Lamp.ON, Press.TOGGLE)
    assert LAMP.transition(Lamp.OFF, Press.SMASH) == Barred(Lamp.OFF, Press.SMASH, BarCause.UNDECLARED)
    assert LAMP.transition(Lamp.BROKEN, Press.TOGGLE) == Barred(Lamp.BROKEN, Press.TOGGLE, BarCause.TERMINAL)


def test_a_table_that_leaves_a_terminal_state_is_refused_at_build() -> None:
    with pytest.raises(MachineError):
        Machine({(Lamp.BROKEN, Press.TOGGLE): Lamp.OFF}, initial=Lamp.OFF, terminal=frozenset({Lamp.BROKEN}))


def test_the_checker_accepts_a_well_formed_machine() -> None:
    check_machine(LAMP, Lamp, Press)


def test_the_checker_names_an_unreachable_state_and_a_dead_end() -> None:
    sloppy = Machine({(Lamp.OFF, Press.TOGGLE): Lamp.ON}, initial=Lamp.OFF)
    with pytest.raises(AssertionError) as caught:
        check_machine(sloppy, Lamp, Press)
    text = str(caught.value)
    assert "unreachable state 'broken'" in text
    assert "dead end 'broken'" in text
    assert "dead end 'on'" in text


@given(st.lists(st.sampled_from(list(Press)), max_size=30))
def test_any_run_of_events_stays_on_the_table_and_never_leaves_a_terminal_state(events: list[Press]) -> None:
    state = LAMP.initial
    for event in events:
        outcome = LAMP.transition(state, event)
        match outcome:
            case Shifted(before, after, _):
                assert before is state
                assert LAMP.moves[(before, event)] is after
                state = after
            case Barred(_, _, cause):
                assert (state, event) not in LAMP.moves
                assert (cause is BarCause.TERMINAL) == (state in LAMP.terminal)
            case Raced():
                pytest.fail("no cell was given, so nothing can race")


def _table() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:", isolation_level=None)
    con.execute("CREATE TABLE lamps (id INTEGER PRIMARY KEY, status TEXT NOT NULL, rev INTEGER NOT NULL DEFAULT 0, note TEXT)")
    con.execute("INSERT INTO lamps (id, status) VALUES (1, 'off')")
    con.execute("BEGIN IMMEDIATE")
    return con


def _cell(con: sqlite3.Connection, rev: int) -> Cell:
    return Cell(con, "lamps", "id", 1, rev, frozenset({"lamps"}), also={"note": "pressed"})


def test_a_move_with_a_cell_is_written_once_and_the_second_writer_lost_the_race() -> None:
    with closing(_table()) as con:
        assert LAMP.transition(Lamp.OFF, Press.TOGGLE, at=_cell(con, 0)) == Shifted(Lamp.OFF, Lamp.ON, Press.TOGGLE)
        assert con.execute("SELECT status, rev, note FROM lamps").fetchone() == ("on", 1, "pressed")
        assert LAMP.transition(Lamp.OFF, Press.TOGGLE, at=_cell(con, 0)) == Raced(Lamp.OFF, Press.TOGGLE)
        assert con.execute("SELECT status, rev FROM lamps").fetchone() == ("on", 1)


def test_a_writer_that_believes_a_stale_state_loses_even_at_the_current_revision() -> None:
    with closing(_table()) as con:
        assert LAMP.transition(Lamp.ON, Press.SMASH, at=_cell(con, 0)) == Raced(Lamp.ON, Press.SMASH)
        assert con.execute("SELECT status, rev FROM lamps").fetchone() == ("off", 0)


def test_a_barred_event_writes_nothing() -> None:
    with closing(_table()) as con:
        assert isinstance(LAMP.transition(Lamp.OFF, Press.SMASH, at=_cell(con, 0)), Barred)
        assert con.execute("SELECT status, rev, note FROM lamps").fetchone() == ("off", 0, None)


_MOVES = st.dictionaries(st.tuples(st.sampled_from(list(Lamp)), st.sampled_from(list(Press))), st.sampled_from(list(Lamp)), max_size=6)


def _closure(moves: dict[tuple[Lamp, Press], Lamp], start: Lamp) -> set[Lamp]:
    seen = {start}
    grew = True
    while grew:
        grew = False
        for (before, _), after in moves.items():
            if before in seen and after not in seen:
                seen.add(after)
                grew = True
    return seen


@given(_MOVES, st.sets(st.sampled_from(list(Lamp))))
def test_the_checker_passes_exactly_the_tables_that_reach_every_state_and_end_only_in_terminals(
    moves: dict[tuple[Lamp, Press], Lamp], terminal: set[Lamp]
) -> None:
    try:
        machine = Machine(moves, initial=Lamp.OFF, terminal=frozenset(terminal))
    except MachineError:
        assert any(before in terminal for before, _ in moves)
        return
    leaves = {before for before, _ in moves}
    well_formed = _closure(moves, Lamp.OFF) == set(Lamp) and all(s in leaves or s in terminal for s in Lamp)
    try:
        check_machine(machine, Lamp, Press)
    except AssertionError:
        assert not well_formed
    else:
        assert well_formed
