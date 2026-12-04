"""A file database holding one outbox table and the gate. Each "process" opens its own fixed connection, as a restart would."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from any_outbox import Outbox, outbox_ddl
from sqlite_store import Schema, Store, StoreConnection, clear_filesystem_cache

from any_drain import Gate, gate_ddl

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Callable, Generator
    from pathlib import Path

KINDS = ("claim", "land")


@pytest.fixture
def schema() -> Schema:
    return Schema(version=1, ddl=outbox_ddl("action", KINDS) + gate_ddl(), steps={}, name="drain test", revisioned=frozenset({"action"}))


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "drain.db"


@pytest.fixture
def connections(schema: Schema, path: Path) -> Generator[Callable[[], StoreConnection]]:
    clear_filesystem_cache()
    store = Store(schema)
    opened: list[sqlite3.Connection] = []

    def process() -> StoreConnection:
        """A new process: its own fixed connection (a shared writer would be silently replaced when busy)."""
        con = store.open_rw(path)
        assert con is not None
        opened.append(con)
        return StoreConnection(lambda: con, schema.version)

    yield process
    for con in opened:
        con.close()
    clear_filesystem_cache()


@pytest.fixture
def outbox(connections: Callable[[], StoreConnection]) -> Outbox:
    return Outbox(connections(), "action")


@pytest.fixture
def gate(outbox: Outbox) -> Gate:
    return Gate(outbox)
