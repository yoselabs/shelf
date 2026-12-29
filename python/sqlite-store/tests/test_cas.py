from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from sqlite_store import cas_update

if TYPE_CHECKING:
    from pathlib import Path

    from sqlite_store import Store


def test_cas_conflicts_and_empty_update(tmp_path: Path, store: Store) -> None:
    con = store.shared_rw(tmp_path / "journal.db")
    assert con is not None
    con.execute("INSERT INTO item VALUES ('a', 'old', 0)")
    with store.begin_immediate(con):
        assert store.cas_update(con, "item", "id", "a", 0, value="new")
        assert not store.cas_update(con, "item", "id", "a", 0, value="stale")
        assert not store.cas_update(con, "item", "id", "absent", 0, value="missing")
        assert store.cas_update(con, "item", "id", "a", 1)
    assert con.execute("SELECT * FROM item").fetchall() == [("a", "new", 2)]


def test_cas_refuses_unrevisioned_and_identity_changes(tmp_path: Path, store: Store) -> None:
    con = store.shared_rw(tmp_path / "journal.db")
    assert con is not None
    with store.begin_immediate(con):
        with pytest.raises(ValueError, match="unrevisioned"):
            store.cas_update(con, "detail", "id", "a", 0)
        with pytest.raises(ValueError, match="unrevisioned"):
            store.cas_update(con, "item", "id", "a", 0, id="b")


def test_cas_requires_caller_transaction_and_quotes_identifiers(tmp_path: Path, store: Store) -> None:
    con = store.shared_rw(tmp_path / "journal.db")
    assert con is not None
    with pytest.raises(ValueError, match="caller-owned transaction"):
        store.cas_update(con, "item", "id", "a", 0, value="new")
    con.execute('CREATE TABLE "odd""table" ("key""col" TEXT, "value""col" TEXT, rev INTEGER)')
    con.execute("INSERT INTO \"odd\"\"table\" VALUES ('a', 'old', 0)")
    with store.begin_immediate(con):
        assert cas_update(con, 'odd"table', 'key"col', "a", 0, revisioned=frozenset({'odd"table'}), **{'value"col': "new"})
    assert con.execute('SELECT "value""col", rev FROM "odd""table"').fetchone() == ("new", 1)


def test_cas_composite_key_and_predicate(tmp_path: Path, store: Store) -> None:
    con = store.shared_rw(tmp_path / "journal.db")
    assert con is not None
    con.execute('CREATE TABLE "job" (a TEXT, b INTEGER, phase TEXT, note TEXT, rev INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (a, b))')
    con.execute("INSERT INTO job VALUES ('x', 1, 'new', NULL, 0), ('x', 2, 'new', NULL, 0)")
    with store.begin_immediate(con):
        job = frozenset({"job"})
        assert not cas_update(con, "job", ("a", "b"), ("x", 1), 0, revisioned=job, where="phase=?", where_args=("done",), note="n")
        guard = {"where": "phase=? AND note IS NULL", "where_args": ("new",)}
        assert cas_update(con, "job", ("a", "b"), ("x", 1), 0, revisioned=job, **guard, note="n", phase="done")
        assert not cas_update(con, "job", ("a", "b"), ("x", 1), 0, revisioned=frozenset({"job"}), note="again")
        with pytest.raises(ValueError, match="equal-length"):
            cas_update(con, "job", ("a", "b"), ("x",), 0, revisioned=frozenset({"job"}), note="n")
        with pytest.raises(ValueError, match="unrevisioned"):
            cas_update(con, "job", ("a", "b"), ("x", 1), 1, revisioned=frozenset({"job"}), b=9)
    assert con.execute("SELECT b, phase, note, rev FROM job ORDER BY b").fetchall() == [(1, "done", "n", 1), (2, "new", None, 0)]
