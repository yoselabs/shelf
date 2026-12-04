from __future__ import annotations

import sqlite3
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest
from sqlite_store import Schema, SchemaError, Store, StoreUnavailable, ddl_digest, open_ro, recorded_version
from sqlite_store.testing import assert_ddl_pinned, memory_connection

if TYPE_CHECKING:
    from pathlib import Path


def test_ddl_digest_is_sha256_hex_of_the_text() -> None:
    assert ddl_digest("") == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


def test_pinned_digest_refuses_a_ddl_edit_without_a_version_bump(schema: Schema) -> None:
    pinned = replace(schema, pinned_digest=schema.ddl_digest)
    assert pinned.pinned_digest == schema.ddl_digest
    with pytest.raises(SchemaError, match="without a schema version bump"):
        replace(pinned, ddl=schema.ddl + "CREATE TABLE extra (id TEXT);")


def test_assert_ddl_pinned(schema: Schema) -> None:
    assert_ddl_pinned(schema, {schema.version: schema.ddl_digest})
    with pytest.raises(AssertionError, match="without a schema version bump"):
        assert_ddl_pinned(schema, {schema.version: "0" * 64})
    with pytest.raises(AssertionError, match="no DDL digest pinned"):
        assert_ddl_pinned(schema, {})


def test_required_tables_refuse_a_same_version_file_missing_one(tmp_path: Path, schema: Schema) -> None:
    gated = replace(schema, required_tables=True)
    path = tmp_path / "journal.db"
    con = Store(gated).open_rw(path)
    assert con is not None
    con.execute("DROP TABLE detail")
    con.close()
    for opener in (Store(gated).open_rw, Store(gated).open_ro):
        with pytest.raises(SchemaError, match="missing required tables: detail"):
            opener(path)
    assert open_ro(path, schema) is not None  # opt-in: the default schema does not look


def test_required_tables_accept_a_complete_file(tmp_path: Path, schema: Schema) -> None:
    gated = replace(schema, required_tables=True)
    store = Store(gated)
    for opener in (store.open_rw, store.open_ro):
        con = opener(tmp_path / "journal.db")
        assert con is not None
        con.close()


def test_recorded_version_reads_without_a_schema(tmp_path: Path, schema: Schema) -> None:
    path = tmp_path / "journal.db"
    with pytest.raises(StoreUnavailable, match="could not be read"):
        recorded_version(path)
    con = Store(schema).open_rw(path)
    assert con is not None
    con.close()
    assert recorded_version(path) == schema.version
    (tmp_path / "junk.db").write_bytes(b"not a database" * 100)
    with pytest.raises(StoreUnavailable):
        recorded_version(tmp_path / "junk.db")


def test_memory_connection_holds_the_schema(schema: Schema) -> None:
    with memory_connection(schema) as con:
        assert con.execute("PRAGMA user_version").fetchone() == (schema.version,)
        assert con.execute("PRAGMA foreign_keys").fetchone() == (1,)
        con.execute("INSERT INTO item VALUES ('a', 'v', 0)")
        with pytest.raises(sqlite3.IntegrityError):
            con.execute("INSERT INTO detail VALUES ('d', 'missing')")
