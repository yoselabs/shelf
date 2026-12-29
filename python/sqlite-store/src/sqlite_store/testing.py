from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from typing import TYPE_CHECKING

from sqlite_store.schema_gate import create_statements

if TYPE_CHECKING:
    from collections.abc import Generator, Mapping

    from sqlite_store.store import Schema


@contextmanager
def memory_connection(schema: Schema) -> Generator[sqlite3.Connection]:
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as con:
        con.execute("PRAGMA foreign_keys=ON")
        for statement in create_statements(schema.ddl):
            con.execute(statement)
        con.execute(f"PRAGMA user_version={schema.version}")
        yield con


def assert_ddl_pinned(schema: Schema, pins: Mapping[int, str]) -> None:
    pinned = pins.get(schema.version)
    if pinned is None:
        message = f"no DDL digest pinned for schema version {schema.version}: {schema.ddl_digest}"
        raise AssertionError(message)
    if pinned != schema.ddl_digest:
        message = f"{schema.name} DDL changed without a schema version bump (v{schema.version}): {schema.ddl_digest}"
        raise AssertionError(message)
