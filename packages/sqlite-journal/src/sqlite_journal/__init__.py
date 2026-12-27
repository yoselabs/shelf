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
    "input TEXT NOT NULL, value TEXT NOT NULL, at REAL NOT NULL, visit INTEGER NOT NULL DEFAULT 1, state TEXT NOT NULL DEFAULT 'done')"
)
_ADDED = (("visit", "INTEGER NOT NULL DEFAULT 1"), ("state", "TEXT NOT NULL DEFAULT 'done'"))
_INDEX = "CREATE INDEX IF NOT EXISTS journal_run ON journal (run, id)"


class SqliteJournal:
    def __init__(self, store: Path | str | sqlite3.Connection) -> None:
        self._conn = store if isinstance(store, sqlite3.Connection) else sqlite_sidecar.connect(store)
        self._lock = threading.Lock()
        with sqlite_sidecar.transaction(self._conn):
            self._conn.execute(_SCHEMA)
            have = {row[1] for row in self._conn.execute("PRAGMA table_info(journal)")}
            for column, kind in _ADDED:
                if column not in have:
                    self._conn.execute(f"ALTER TABLE journal ADD COLUMN {column} {kind}")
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
                "INSERT INTO journal (run, stage, version, input, value, at, visit, state) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (entry.run, fp.stage, fp.version, fp.input, entry.value, entry.at, fp.visit, entry.state),
            )

    def _read(self, run: str) -> tuple[Entry, ...]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT stage, version, input, value, at, visit, state, id FROM journal WHERE run = ? ORDER BY id", (run,)
            ).fetchall()
        return tuple(
            Entry(run, Fingerprint(stage, version, digest, visit), value, at, state, seq)
            for stage, version, digest, value, at, visit, state, seq in rows
        )
