"""The table's DDL and its one upgrade. A DDL statement has no ';' inside (sqlite-store splits on it)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlite_store import Schema

if TYPE_CHECKING:
    import sqlite3

_TABLE = """
    CREATE TABLE work (
        key TEXT PRIMARY KEY,
        kind TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('pending', 'done', 'permanent', 'quarantined', 'cancelled')),
        attempts INTEGER NOT NULL DEFAULT 0,
        last_error TEXT,
        fp TEXT,
        next_try_at REAL NOT NULL,
        priority INTEGER NOT NULL DEFAULT 0,
        payload TEXT NOT NULL,
        retry TEXT,
        cancel_requested INTEGER NOT NULL DEFAULT 0
    )
"""
_INDEX = "CREATE INDEX work_due ON work (status, priority, next_try_at)"


def _v1_to_v2(con: sqlite3.Connection) -> None:
    """The status CHECK grows ``cancelled``, which SQLite can only do by rebuilding the table; every row is kept."""
    con.execute("DROP INDEX work_due")
    con.execute("ALTER TABLE work RENAME TO work_v1")
    con.execute(_TABLE)
    con.execute(
        "INSERT INTO work (rowid, key, kind, status, attempts, last_error, fp, next_try_at, priority, payload) "
        "SELECT rowid, key, kind, status, attempts, last_error, fp, next_try_at, priority, payload FROM work_v1"
    )
    con.execute("DROP TABLE work_v1")
    con.execute(_INDEX)


SCHEMA = Schema(version=2, name="any-work", ddl=f"{_TABLE};\n{_INDEX}", steps={1: _v1_to_v2})
