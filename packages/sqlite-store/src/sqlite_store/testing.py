"""Test helpers for a consumer's own suite: an in-memory database of a Schema, and the DDL pin check."""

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
    """A fresh in-memory database holding `schema`'s DDL at its version (autocommit, foreign keys on), closed on exit.

    Not WAL and not a Store: it is for tests of queries, constraints and transitions that need no file.
    Use as a pytest fixture body: `with memory_connection(SCHEMA) as con: yield con`.
    """
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as con:
        con.execute("PRAGMA foreign_keys=ON")
        for statement in create_statements(schema.ddl):
            con.execute(statement)
        con.execute(f"PRAGMA user_version={schema.version}")
        yield con


def assert_ddl_pinned(schema: Schema, pins: Mapping[int, str]) -> None:
    """Fail when `schema.ddl`'s sha256 differs from the digest pinned for its version (a DDL edit needs a version bump)."""
    pinned = pins.get(schema.version)
    if pinned is None:
        message = f"no DDL digest pinned for schema version {schema.version}: {schema.ddl_digest}"
        raise AssertionError(message)
    if pinned != schema.ddl_digest:
        message = f"{schema.name} DDL changed without a schema version bump (v{schema.version}): {schema.ddl_digest}"
        raise AssertionError(message)
