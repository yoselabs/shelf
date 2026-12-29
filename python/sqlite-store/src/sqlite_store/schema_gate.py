from __future__ import annotations

import sqlite3
from contextlib import closing
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

from content_digest import digest_text

from sqlite_store.connection import StoreUnavailable

if TYPE_CHECKING:
    import os


def ddl_digest(ddl: str) -> str:
    return digest_text(ddl, length=64)


def create_statements(ddl: str) -> list[str]:
    return [statement for statement in ddl.split(";") if statement.strip()]


def tables_of(con: sqlite3.Connection) -> frozenset[str]:
    rows = con.execute("SELECT name FROM main.sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite\\_%' ESCAPE '\\'")
    return frozenset(row[0] for row in rows)


@cache
def required_tables(ddl: str) -> frozenset[str]:
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as con:
        for statement in create_statements(ddl):
            con.execute(statement)
        return tables_of(con)


def missing_tables(con: sqlite3.Connection, ddl: str) -> frozenset[str]:
    return required_tables(ddl) - tables_of(con)


def recorded_version(path: str | os.PathLike[str]) -> int:
    try:
        with closing(sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)) as con:
            return int(con.execute("PRAGMA user_version").fetchone()[0])
    except (sqlite3.Error, OSError, ValueError) as error:
        message = f"schema version of {path} could not be read"
        raise StoreUnavailable(message) from error
