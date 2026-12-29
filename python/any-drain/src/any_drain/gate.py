from __future__ import annotations

from typing import TYPE_CHECKING

from any_outbox import unfinished

from any_drain.model import Boundary, GateClosedError, Phase

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Callable

    from any_outbox import Outbox

_OPEN = Boundary(generation=0, phase=Phase.OPEN)


def gate_ddl(table: str = "drain_gate") -> str:
    if not table.isidentifier():
        message = f"gate table name {table!r} is not an identifier"
        raise ValueError(message)
    phases = ",".join(f"'{each.value}'" for each in Phase)
    return (
        f"CREATE TABLE {table} (singleton INTEGER PRIMARY KEY CHECK(singleton=1), "
        f"generation INTEGER NOT NULL CHECK(generation>=1), phase TEXT NOT NULL CHECK(phase IN ({phases})));"
    )


class Gate:
    def __init__(self, outbox: Outbox, table: str = "drain_gate") -> None:
        if not table.isidentifier():
            message = f"gate table name {table!r} is not an identifier"
            raise ValueError(message)
        self.outbox, self.table = outbox, table

    def read(self, con: sqlite3.Connection) -> Boundary:
        row = con.execute(f"SELECT generation,phase FROM {self.table} WHERE singleton=1").fetchone()  # noqa: S608
        return _OPEN if row is None else Boundary(generation=int(row[0]), phase=Phase(str(row[1])))

    def boundary(self) -> Boundary:
        with self.outbox.db.read() as con:
            return self.read(con)

    def admit(self, con: sqlite3.Connection) -> None:
        if self.read(con).phase is not Phase.OPEN:
            message = "new work is refused: a drain was requested"
            raise GateClosedError(message)

    def admit_at(self, generation: int) -> Callable[[sqlite3.Connection], None]:

        def admit(con: sqlite3.Connection) -> None:
            current = self.read(con)
            if current.phase is not Phase.OPEN or current.generation != generation:
                message = f"new work is refused: the gate is not open at generation {generation}"
                raise GateClosedError(message)

        return admit

    def request(self) -> Boundary:
        with self.outbox.db.write() as con:
            before = self.read(con)
            if before.phase is not Phase.OPEN:
                return before
            after = Boundary(generation=before.generation + 1, phase=Phase.DRAINING)
            con.execute(
                f"INSERT INTO {self.table}(singleton,generation,phase) VALUES(1,?,?) "
                "ON CONFLICT(singleton) DO UPDATE SET generation=excluded.generation,phase=excluded.phase",
                (after.generation, after.phase.value),
            )
            return after

    def complete(self, generation: int) -> bool:
        with self.outbox.db.write() as con:
            current = self.read(con)
            if current.generation != generation or current.phase is Phase.OPEN or unfinished(con, self.outbox.table):
                return False
            con.execute(f"UPDATE {self.table} SET phase=? WHERE singleton=1", (Phase.COMPLETE.value,))  # noqa: S608
            return True

    def reopen(self, expected: Boundary) -> Boundary | None:
        with self.outbox.db.write() as con:
            current = self.read(con)
            if current != expected or current.phase is not Phase.COMPLETE or unfinished(con, self.outbox.table):
                return None
            reopened = Boundary(generation=current.generation + 1, phase=Phase.OPEN)
            con.execute(f"UPDATE {self.table} SET phase=?,generation=? WHERE singleton=1", (reopened.phase.value, reopened.generation))  # noqa: S608
            return reopened

    def drained(self) -> bool:
        with self.outbox.db.read() as con:
            return self.read(con).phase is Phase.COMPLETE and not unfinished(con, self.outbox.table)
