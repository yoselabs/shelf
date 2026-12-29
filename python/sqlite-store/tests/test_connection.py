from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

import pytest
from sqlite_store import StoreConnection, StoreUnavailable

if TYPE_CHECKING:
    from pathlib import Path

    from sqlite_store import Store


def test_session_reads_and_writes_in_a_transaction(tmp_path: Path, store: Store) -> None:
    link = store.connection(tmp_path / "journal.db")
    link.warm()
    with link.write() as con:
        con.execute("INSERT INTO item VALUES ('a', 'v', 0)")
        assert store.cas_update(con, "item", "id", "a", 0, value="w")
    with link.read() as con:
        assert con.execute("SELECT value, rev FROM item").fetchall() == [("w", 1)]
    with pytest.raises(StoreUnavailable, match="operation failed"), link.write() as con:
        con.execute("INSERT INTO item VALUES ('a', 'dup', 0)")


def test_sqlite_errors_become_store_unavailable_and_roll_back(tmp_path: Path, store: Store) -> None:
    link = store.connection(tmp_path / "journal.db")
    with pytest.raises(StoreUnavailable) as raised, link.write() as con:
        con.execute("INSERT INTO item VALUES ('b', 'x', 0)")
        con.execute("INSERT INTO nosuch VALUES (1)")
    assert isinstance(raised.value.__cause__, sqlite3.Error)
    with link.read() as con:
        assert con.execute("SELECT count(*) FROM item").fetchone() == (0,)


def test_unavailable_storage_and_other_schema_version() -> None:
    with pytest.raises(StoreUnavailable, match="unavailable or incompatible"), StoreConnection(lambda: None, 1).read():
        pass
    con = sqlite3.connect(":memory:")
    con.execute("PRAGMA user_version=3")
    with pytest.raises(StoreUnavailable, match="unavailable or incompatible"), StoreConnection(lambda: con, 4, name="jobs").read():
        pass
    with StoreConnection(lambda: con, 3).read() as seen:
        assert seen is con


def test_busy_ms_sets_the_wait_per_call(tmp_path: Path, store: Store) -> None:
    path = tmp_path / "journal.db"
    short = store.shared_rw(path, busy_ms=1500)
    assert short is not None
    assert short.execute("PRAGMA busy_timeout").fetchone() == (1500,)
    again = store.shared_rw(path)
    assert again is short
    assert again.execute("PRAGMA busy_timeout").fetchone() == (5000,)
    fresh = store.open_rw(tmp_path / "other.db", busy_ms=250)
    assert fresh is not None
    assert fresh.execute("PRAGMA busy_timeout").fetchone() == (250,)
    fresh.close()
    with pytest.raises(ValueError, match="busy_ms"):
        store.shared_rw(path, busy_ms=-1)
