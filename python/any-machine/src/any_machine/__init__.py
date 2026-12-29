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
    pass


class BarCause(StrEnum):
    TERMINAL = "terminal"
    UNDECLARED = "undeclared"


@dataclass(frozen=True)
class Shifted[S: StrEnum, E: StrEnum]:
    before: S
    after: S
    event: E


@dataclass(frozen=True)
class Barred[S: StrEnum, E: StrEnum]:
    state: S
    event: E
    cause: BarCause


@dataclass(frozen=True)
class Raced[S: StrEnum, E: StrEnum]:
    state: S
    event: E


@dataclass(frozen=True)
class Cell:
    con: sqlite3.Connection = field(repr=False)
    table: str
    key_col: str
    key: SqlValue
    rev: int
    revisioned: frozenset[str]
    state_col: str = "status"
    also: Mapping[str, SqlValue] = field(default_factory=dict[str, "SqlValue"])


class Machine[S: StrEnum, E: StrEnum]:
    def __init__(self, moves: Mapping[tuple[S, E], S], *, initial: S, terminal: frozenset[S] = frozenset()) -> None:
        for state, _ in moves:
            if state in terminal:
                message = f"{state.value!r} is terminal but the table moves out of it"
                raise MachineError(message)
        self.moves = dict(moves)
        self.initial = initial
        self.terminal = terminal

    def transition(self, current: S, event: E, *, at: Cell | None = None) -> Shifted[S, E] | Barred[S, E] | Raced[S, E]:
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
