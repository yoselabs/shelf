from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from functools import partial
from typing import TYPE_CHECKING, Self

import aiosqlite
from sqlite_sidecar import connect
from sqlite_store import DEFAULT_BUSY_MS, Schema, SchemaError, StoreUnavailable, open_ro, open_rw

from sqlite_resource.cas import SqlValue, cas_statement

if TYPE_CHECKING:
    from pathlib import Path
    from types import TracebackType

OnOpen = Callable[[aiosqlite.Connection], Awaitable[None]]

_DEFAULT_PRAGMAS: tuple[str, ...] = ("journal_mode=WAL",)
_CHUNK = 64

Opener = Callable[["Path"], sqlite3.Connection]


def _opened(con: sqlite3.Connection | None, schema: Schema) -> sqlite3.Connection:
    if con is None:
        message = f"{schema.name} unavailable"
        raise StoreUnavailable(message)
    return con


def _open_writable(schema: Schema, busy_ms: int, path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    return _opened(open_rw(path, schema, busy_ms=busy_ms), schema)


def _open_readable(schema: Schema, busy_ms: int, path: Path) -> sqlite3.Connection:
    return _opened(open_ro(path, schema, busy_ms=busy_ms), schema)


class SqliteResource:
    def __init__(
        self,
        db_path: Path,
        *,
        pragmas: Sequence[str] | None = None,
        on_open: OnOpen | None = None,
        schema: Schema | None = None,
        busy_ms: int = DEFAULT_BUSY_MS,
    ) -> None:
        self._db_path = db_path
        self._schema = schema
        self._pragmas = tuple(_DEFAULT_PRAGMAS if pragmas is None and schema is None else pragmas or ())
        self._on_open = on_open
        self._opener: Opener | None = None if schema is None else partial(_open_writable, schema, busy_ms)
        self._conn: aiosqlite.Connection | None = None
        self._lock = asyncio.Lock()
        self._tx_lock = asyncio.Lock()

    @classmethod
    def read_only(cls, db_path: Path, schema: Schema, *, busy_ms: int = DEFAULT_BUSY_MS) -> Self:
        resource = cls(db_path, schema=schema, busy_ms=busy_ms)
        resource._opener = partial(_open_readable, schema, busy_ms)
        return resource

    async def ensure(self) -> aiosqlite.Connection:
        if self._conn is not None:
            return self._conn
        async with self._lock:
            if self._conn is None:
                self._conn = await self._open()
            return self._conn

    async def _connect(self) -> aiosqlite.Connection:
        if self._opener is not None:
            return await self._connect_checked(self._opener)
        await asyncio.to_thread(self._db_path.parent.mkdir, parents=True, exist_ok=True)
        return await aiosqlite.connect(self._db_path)

    async def _connect_checked(self, opener: Opener) -> aiosqlite.Connection:
        refusal: list[Exception] = []

        def connector() -> sqlite3.Connection:
            try:
                return opener(self._db_path)
            except (StoreUnavailable, SchemaError, sqlite3.Error, OSError) as error:
                refusal.append(error)
                return connect(":memory:")

        conn = await aiosqlite.Connection(connector, _CHUNK)
        if refusal:
            await conn.close()
            raise refusal[0]
        return conn

    async def _open(self) -> aiosqlite.Connection:
        conn = await self._connect()
        for pragma in self._pragmas:
            await conn.execute(f"PRAGMA {pragma}")
        if self._on_open is not None:
            await self._on_open(conn)
        await conn.commit()
        return conn

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            msg = "SqliteResource.conn accessed before ensure() opened the connection"
            raise RuntimeError(msg)
        return self._conn

    @asynccontextmanager
    async def transaction(self) -> AsyncGenerator[aiosqlite.Connection]:
        conn = await self.ensure()
        async with self._tx_lock:
            await conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
                await conn.commit()
            except BaseException as error:
                await conn.rollback()
                if isinstance(error, sqlite3.DatabaseError):
                    await self._evict(conn)
                raise

    async def fetchone(self, sql: str, parameters: Sequence[SqlValue] = ()) -> tuple[object, ...] | None:
        rows = await self.fetchall(sql, parameters)
        return rows[0] if rows else None

    async def fetchall(self, sql: str, parameters: Sequence[SqlValue] = ()) -> list[tuple[object, ...]]:
        conn = await self.ensure()
        async with self._tx_lock:
            return [tuple(row) for row in await conn.execute_fetchall(sql, parameters)]

    async def cas_update(
        self,
        table: str,
        key_col: str | Sequence[str],
        key: SqlValue | Sequence[SqlValue],
        rev: int,
        *,
        where: str | None = None,
        where_args: Sequence[SqlValue] = (),
        **cols: SqlValue,
    ) -> bool:
        if self._schema is None:
            message = "cas_update needs a schema"
            raise ValueError(message)
        conn = self.conn
        sql, parameters = cas_statement(
            table,
            key_col,
            key,
            rev,
            revisioned=self._schema.revisioned,
            where=where,
            where_args=where_args,
            cols=cols,
            in_transaction=conn.in_transaction,
        )
        return (await conn.execute(sql, parameters)).rowcount == 1

    async def _evict(self, conn: aiosqlite.Connection) -> None:
        async with self._lock:
            if self._conn is conn:
                self._conn = None
                await conn.close()

    async def close(self) -> None:
        if self._conn is None:
            return
        async with self._lock:
            if self._conn is not None:
                await self._conn.close()
                self._conn = None

    async def __aenter__(self) -> Self:
        await self.ensure()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.close()


__all__ = ("OnOpen", "SqliteResource", "StoreUnavailable")
