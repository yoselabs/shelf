from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import TYPE_CHECKING

from sqlite_sidecar import transaction

if TYPE_CHECKING:
    from collections.abc import Callable, Generator
    from contextlib import AbstractContextManager


class StoreUnavailable(Exception):  # noqa: N818
    pass


class StoreConnection:
    def __init__(
        self,
        connect: Callable[[], sqlite3.Connection | None],
        version: int,
        begin: Callable[[sqlite3.Connection], AbstractContextManager[object]] = transaction,
        name: str = "database",
    ) -> None:
        self.connect, self.version, self.begin, self.name = connect, version, begin, name

    def warm(self) -> None:
        with self.read():
            pass

    def read(self) -> AbstractContextManager[sqlite3.Connection]:
        return self._session(write=False)

    def write(self) -> AbstractContextManager[sqlite3.Connection]:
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
