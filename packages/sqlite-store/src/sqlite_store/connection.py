"""One checked connection per store, with one typed error for any storage failure."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import TYPE_CHECKING

from sqlite_sidecar import transaction

if TYPE_CHECKING:
    from collections.abc import Callable, Generator
    from contextlib import AbstractContextManager


class StoreUnavailable(Exception):  # noqa: N818 - a state, not an error class name
    """The store could not be opened, is not the expected schema version, or a SQLite operation failed."""


class StoreConnection:
    """The connection for one store: schema version checked on every use, writes in a transaction.

    `connect` returns a connection or None (unavailable). `begin` is the writer transaction; a
    `Store` passes its `begin_immediate` so a failed shared writer is evicted (see `Store.connection`).
    Any `sqlite3.Error` or `ValueError` raised while connecting or inside `read`/`write` becomes
    `StoreUnavailable` (cause chained). It has no query of its own: the caller's SQL runs on the
    yielded connection.
    """

    def __init__(
        self,
        connect: Callable[[], sqlite3.Connection | None],
        version: int,
        begin: Callable[[sqlite3.Connection], AbstractContextManager[object]] = transaction,
        name: str = "database",
    ) -> None:
        self.connect, self.version, self.begin, self.name = connect, version, begin, name

    def warm(self) -> None:
        """Open (and on first use check) the connection now; StoreUnavailable when it cannot."""
        with self.read():
            pass

    def read(self) -> AbstractContextManager[sqlite3.Connection]:
        """Yield the checked connection for reads."""
        return self._session(write=False)

    def write(self) -> AbstractContextManager[sqlite3.Connection]:
        """Yield the checked connection inside `begin`'s transaction (commit on success, roll back on any error)."""
        return self._session(write=True)

    @contextmanager
    def _session(self, *, write: bool) -> Generator[sqlite3.Connection]:
        try:
            con = self.connect()
            if con is None or con.execute("PRAGMA user_version").fetchone() != (self.version,):
                message = f"{self.name} unavailable or incompatible"
                raise StoreUnavailable(message)
            if write:
                with self.begin(con):
                    yield con
            else:
                yield con
        except (sqlite3.Error, ValueError) as error:
            message = f"{self.name} operation failed"
            raise StoreUnavailable(message) from error
