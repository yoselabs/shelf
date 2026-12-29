from __future__ import annotations

from typing import TYPE_CHECKING, cast

from sqlite_store import SqlValue, cas_update

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Mapping, Sequence


class _Rows:
    rowcount = 1


class _Recorder:
    def __init__(self, *, in_transaction: bool) -> None:
        self.in_transaction = in_transaction
        self.statement: tuple[str, tuple[SqlValue, ...]] | None = None

    def execute(self, sql: str, parameters: tuple[SqlValue, ...]) -> _Rows:
        self.statement = (sql, parameters)
        return _Rows()


def cas_statement(
    table: str,
    key_col: str | Sequence[str],
    key: SqlValue | Sequence[SqlValue],
    rev: int,
    *,
    revisioned: frozenset[str],
    where: str | None,
    where_args: Sequence[SqlValue],
    cols: Mapping[str, SqlValue],
    in_transaction: bool,
) -> tuple[str, tuple[SqlValue, ...]]:
    recorder = _Recorder(in_transaction=in_transaction)
    connection = cast("sqlite3.Connection", recorder)
    cas_update(connection, table, key_col, key, rev, revisioned=revisioned, where=where, where_args=where_args, **cols)
    if recorder.statement is None:
        message = "cas_update built no statement"
        raise RuntimeError(message)
    return recorder.statement
