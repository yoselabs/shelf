"""A declared state machine: the table says which event moves which state to which; nothing else moves.

The states and the events are two enums. ``Machine.transition(current, event)`` answers with a typed outcome and, given a
:class:`Cell` (a row of a revisioned sqlite table), applies the move with sqlite-store's compare-and-swap, so two writers
cannot both move the same row: the loser gets :class:`Raced`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlite_store import cas_update

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Mapping

    from sqlite_store import SqlValue

__all__ = ["BarCause", "Barred", "Cell", "Machine", "MachineError", "Raced", "Shifted"]


def _quote(column: str) -> str:
    return '"' + column.replace('"', '""') + '"'


class MachineError(Exception):
    """The table is not a table: a terminal state with a way out, or an initial state outside the states it names."""


class BarCause(StrEnum):
    """Why an event did not move the state."""

    TERMINAL = "terminal"  # the state is final: nothing leaves it
    UNDECLARED = "undeclared"  # the table has no move for this event from this state


@dataclass(frozen=True)
class Shifted[S: StrEnum, E: StrEnum]:
    """The event moved ``before`` to ``after`` (equal for a declared self-loop); written when a cell was given."""

    before: S
    after: S
    event: E


@dataclass(frozen=True)
class Barred[S: StrEnum, E: StrEnum]:
    """The table does not allow the event from ``state``; nothing was written."""

    state: S
    event: E
    cause: BarCause


@dataclass(frozen=True)
class Raced[S: StrEnum, E: StrEnum]:
    """The move is allowed but the row was no longer in ``state`` at the revision given (another writer won); nothing was written."""

    state: S
    event: E


@dataclass(frozen=True)
class Cell:
    """The stored row a state lives in: ``state_col`` of the row ``key`` of ``table`` at revision ``rev``.

    ``table`` must be one of ``revisioned`` (sqlite-store's rule). ``con`` must be inside a caller-owned transaction. ``also`` are other
    columns written in the same update as the new state.
    """

    con: sqlite3.Connection = field(repr=False)
    table: str
    key_col: str
    key: SqlValue
    rev: int
    revisioned: frozenset[str]
    state_col: str = "status"
    also: Mapping[str, SqlValue] = field(default_factory=dict[str, "SqlValue"])


class Machine[S: StrEnum, E: StrEnum]:
    """A transition table: ``moves[(state, event)]`` is the state that event leads to. Anything not in it is barred.

    ``initial`` is where a new thing starts; ``terminal`` states have no way out (declaring one is a :class:`MachineError`).
    """

    def __init__(self, moves: Mapping[tuple[S, E], S], *, initial: S, terminal: frozenset[S] = frozenset()) -> None:
        for state, _ in moves:
            if state in terminal:
                message = f"{state.value!r} is terminal but the table moves out of it"
                raise MachineError(message)
        self.moves = dict(moves)
        self.initial = initial
        self.terminal = terminal

    def transition(self, current: S, event: E, *, at: Cell | None = None) -> Shifted[S, E] | Barred[S, E] | Raced[S, E]:
        """Apply ``event`` to ``current``. With ``at``, the move is written first-come: a row no longer ``current`` is :class:`Raced`."""
        if current in self.terminal:
            return Barred(current, event, BarCause.TERMINAL)
        after = self.moves.get((current, event))
        if after is None:
            return Barred(current, event, BarCause.UNDECLARED)
        if at is not None:
            cols: dict[str, SqlValue] = {**at.also, at.state_col: after.value}
            won = cas_update(
                at.con,
                at.table,
                at.key_col,
                at.key,
                at.rev,
                revisioned=at.revisioned,
                where=f"{_quote(at.state_col)}=?",
                where_args=(current.value,),
                **cols,
            )
            if not won:
                return Raced(current, event)
        return Shifted(current, after, event)
