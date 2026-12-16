"""A SQLite adapter for any-pipeline's Journal; see the README."""

from __future__ import annotations

import asyncio
import sqlite3
import threading
from typing import TYPE_CHECKING

import sqlite_sidecar
from any_pipeline import Entry, Fingerprint

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

__all__ = ["SqliteJournal"]

_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS journal ("
    "id INTEGER PRIMARY KEY AUTOINCREMENT, run TEXT NOT NULL, stage TEXT NOT NULL, version TEXT NOT NULL, "
    "input TEXT NOT NULL, value TEXT NOT NULL, at REAL NOT NULL)"
)
_INDEX = "CREATE INDEX IF NOT EXISTS journal_run ON journal (run, id)"


class SqliteJournal:
    """Journal entries in a ``journal`` table of one SQLite file (or connection).

    ``append`` runs ``guard`` and the insert in one ``BEGIN IMMEDIATE`` transaction: when ``guard`` raises, the transaction rolls
    back, nothing is written and the exception propagates. Calls run in a worker thread, one at a time per journal.
    """

    def __init__(self, store: Path | str | sqlite3.Connection) -> None:
        self._conn = store if isinstance(store, sqlite3.Connection) else sqlite_sidecar.connect(store)
        self._lock = threading.Lock()
        with sqlite_sidecar.transaction(self._conn):
            self._conn.execute(_SCHEMA)
            self._conn.execute(_INDEX)

    async def append(self, entry: Entry, *, guard: Callable[[], None]) -> None:
        await asyncio.to_thread(self._append, entry, guard)

    async def read(self, run: str) -> tuple[Entry, ...]:
        return await asyncio.to_thread(self._read, run)

    def _append(self, entry: Entry, guard: Callable[[], None]) -> None:
        fp = entry.fingerprint
        with self._lock, sqlite_sidecar.transaction(self._conn):
            guard()
            self._conn.execute(
                "INSERT INTO journal (run, stage, version, input, value, at) VALUES (?, ?, ?, ?, ?, ?)",
                (entry.run, fp.stage, fp.version, fp.input, entry.value, entry.at),
            )

    def _read(self, run: str) -> tuple[Entry, ...]:
        with self._lock:
            rows = self._conn.execute("SELECT stage, version, input, value, at FROM journal WHERE run = ? ORDER BY id", (run,)).fetchall()
        return tuple(Entry(run, Fingerprint(stage, version, digest), value, at) for stage, version, digest, value, at in rows)
