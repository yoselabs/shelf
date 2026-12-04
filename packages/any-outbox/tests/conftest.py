"""A file database holding one outbox table, opened through sqlite-store like an application would."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from sqlite_store import Schema, Store, clear_filesystem_cache

from any_outbox import Outbox, outbox_ddl

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

KINDS = ("claim", "push")


@pytest.fixture
def schema() -> Schema:
    ddl = outbox_ddl("action", KINDS) + " CREATE TABLE gate (open INTEGER NOT NULL);"
    return Schema(version=1, ddl=ddl, steps={}, name="outbox test", revisioned=frozenset({"action"}))


@pytest.fixture
def store(schema: Schema) -> Generator[Store]:
    clear_filesystem_cache()
    instance = Store(schema)
    yield instance
    instance.close_shared()
    clear_filesystem_cache()


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "outbox.db"


@pytest.fixture
def outbox(store: Store, path: Path) -> Outbox:
    return Outbox(store.connection(path), "action")
