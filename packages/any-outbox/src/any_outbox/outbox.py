"""The outbox: intent, action outside the transaction, result, and reconciliation after a crash."""

from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from sqlite_store import cas_update

from any_outbox.model import Entry, IntentExistsError, InTransactionError, Observed, State

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Callable, Generator

    from sqlite_store import StoreConnection

_COLUMNS = "key,kind,state,owner,payload,result,rev"


def _entry(row: tuple[object, ...]) -> Entry:
    result = row[5]
    return Entry(
        key=str(row[0]),
        kind=str(row[1]),
        state=State(str(row[2])),
        owner=str(row[3]),
        payload=json.loads(str(row[4])),
        result=None if result is None else json.loads(str(result)),
        rev=int(str(row[6])),
    )


def unfinished(con: sqlite3.Connection, table: str) -> tuple[Entry, ...]:
    """Every entry still PENDING or UNCERTAIN, by key. For a caller that reads inside a transaction of its own."""
    rows = con.execute(
        f"SELECT {_COLUMNS} FROM {table} WHERE state IN (?,?) ORDER BY key",  # noqa: S608 - the table name is checked by outbox_ddl's caller
        (State.PENDING.value, State.UNCERTAIN.value),
    ).fetchall()
    return tuple(_entry(row) for row in rows)


@dataclass
class Call:
    """What an action decides about its own entry before the body ends. Nothing said means it finished."""

    state: State = State.DONE
    result: object = None

    def finish(self, result: object = None) -> None:
        self.state, self.result = State.DONE, result

    def release(self, result: object = None) -> None:
        """The action did not happen, so the entry stops being in flight."""
        self.state, self.result = State.RELEASED, result

    def uncertain(self) -> None:
        """The action may or may not have happened; the entry stays unfinished for reconciliation."""
        self.state, self.result = State.UNCERTAIN, None


class Outbox:
    """One outbox table on a `StoreConnection`; the application's schema holds the table (`outbox_ddl`), listed in `revisioned`."""

    def __init__(self, db: StoreConnection, table: str) -> None:
        if not table.isidentifier():
            message = f"outbox table name {table!r} is not an identifier"
            raise ValueError(message)
        self.db, self.table = db, table

    def record(
        self,
        key: str,
        kind: str,
        owner: str,
        payload: object,
        *,
        admit: Callable[[sqlite3.Connection], None] | None = None,
    ) -> Entry:
        """Write the intent as one short transaction of its own. `admit` runs inside it and refuses by raising (a gate, a fence).

        Raises IntentExistsError for a key already recorded and InTransactionError when the connection is already in a transaction.
        """
        with self._write() as con:
            if admit is not None:
                admit(con)
            if con.execute(f"SELECT 1 FROM {self.table} WHERE key=?", (key,)).fetchone() is not None:  # noqa: S608
                message = f"{key!r} is already recorded"
                raise IntentExistsError(message)
            con.execute(
                f"INSERT INTO {self.table}({_COLUMNS}) VALUES(?,?,?,?,?,NULL,0)",
                (key, kind, State.PENDING.value, owner, json.dumps(payload)),
            )
        return Entry(key=key, kind=kind, state=State.PENDING, owner=owner, payload=payload)

    @contextmanager
    def action(
        self,
        key: str,
        kind: str,
        owner: str,
        payload: object,
        *,
        admit: Callable[[sqlite3.Connection], None] | None = None,
    ) -> Generator[Call]:
        """Record the intent, yield with no transaction open, then record what the body decided (finish unless it said otherwise).

        An exception from the body leaves the entry PENDING: its owner may be dead, and reconciliation will ask the world.
        """
        entry = self.record(key, kind, owner, payload, admit=admit)
        self._require_outside()
        call = Call()
        yield call
        if call.state is State.DONE:
            self.finish(entry, call.result)
        elif call.state is State.RELEASED:
            self.release(entry, call.result)
        else:
            self.uncertain(entry)

    def get(self, key: str) -> Entry | None:
        with self.db.read() as con:
            row = con.execute(f"SELECT {_COLUMNS} FROM {self.table} WHERE key=?", (key,)).fetchone()  # noqa: S608
        return None if row is None else _entry(row)

    def pending(self) -> tuple[Entry, ...]:
        with self.db.read() as con:
            return unfinished(con, self.table)

    def finish(self, entry: Entry, result: object = None) -> Entry | None:
        """PENDING to DONE. None when the entry moved on (another reconciler adopted it): its owner no longer owns the outcome."""
        return self._settle(entry, State.DONE, result)

    def release(self, entry: Entry, result: object = None) -> Entry | None:
        """PENDING to RELEASED: the action did not happen. None when the entry moved on."""
        return self._settle(entry, State.RELEASED, result)

    def uncertain(self, entry: Entry) -> Entry | None:
        """PENDING to UNCERTAIN: the world could not say. None when the entry moved on."""
        return self._settle(entry, State.UNCERTAIN, None)

    def adopt(self, entry: Entry, owner: str) -> Entry | None:
        """One compare-and-swap makes `owner` the only reconciler: PENDING or UNCERTAIN to PENDING under it. None when another won."""
        with self._write() as con:
            ours = cas_update(
                con,
                self.table,
                "key",
                entry.key,
                entry.rev,
                revisioned=frozenset({self.table}),
                where="state IN (?,?)",
                where_args=(State.PENDING.value, State.UNCERTAIN.value),
                owner=owner,
                state=State.PENDING.value,
            )
        return replace(entry, owner=owner, state=State.PENDING, rev=entry.rev + 1) if ours else None

    def reconcile(self, entry: Entry, owner: str, world: Callable[[Entry], Observed]) -> Entry | None:
        """Adopt, then ask the world once with no transaction open: HAPPENED finishes, ABSENT releases, UNKNOWN stays UNCERTAIN.

        None means a competing reconciler adopted first; the entry is still unresolved. If `world` raises, the entry stays
        adopted and PENDING under `owner`.
        """
        adopted = self.adopt(entry, owner)
        if adopted is None:
            return None
        self._require_outside()
        match world(adopted):
            case Observed.HAPPENED:
                return self.finish(adopted)
            case Observed.ABSENT:
                return self.release(adopted)
            case Observed.UNKNOWN:
                return self.uncertain(adopted)

    def reconcile_pending(
        self,
        owner: str,
        world: Callable[[Entry], Observed],
        abandoned: Callable[[Entry], bool],
    ) -> tuple[Entry, ...]:
        """One pass: reconcile every UNCERTAIN entry and every PENDING one whose owner `abandoned` says is gone.

        Returns what is still unresolved: live owners' entries, uncertain answers and entries a competitor holds.
        """
        unresolved: list[Entry] = []
        for entry in self.pending():
            if entry.state is State.PENDING and not abandoned(entry):
                unresolved.append(entry)
                continue
            settled = self.reconcile(entry, owner, world)
            if settled is None or settled.state is State.UNCERTAIN:
                unresolved.append(entry if settled is None else settled)
        return tuple(unresolved)

    def _require_outside(self) -> None:
        """The structural guard: an intent or result is its own short transaction and an action runs with none open."""
        with self.db.read() as con:
            if con.in_transaction:
                message = "the connection is inside a write transaction; an outbox step or action needs it closed"
                raise InTransactionError(message)

    @contextmanager
    def _write(self) -> Generator[sqlite3.Connection]:
        self._require_outside()
        with self.db.write() as con:
            yield con

    def _settle(self, entry: Entry, state: State, result: object) -> Entry | None:
        with self._write() as con:
            ours = cas_update(
                con,
                self.table,
                "key",
                entry.key,
                entry.rev,
                revisioned=frozenset({self.table}),
                where="state=?",
                where_args=(State.PENDING.value,),
                state=state.value,
                result=None if result is None else json.dumps(result),
            )
        return replace(entry, state=state, result=result, rev=entry.rev + 1) if ours else None
