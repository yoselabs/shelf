"""Lazy async sqlite connection lifecycle — open once, on first use, under a lock.

:class:`SqliteResource` wraps an :mod:`aiosqlite` connection with lazy first-use
open, an internal lock so concurrent callers race safely, an idempotent close, and
the async context-manager protocol. Schema and pragma setup are caller-supplied, so
the primitive stays domain-free: it knows how to *manage a connection*, never what
tables live inside it.

The app stops caring about aiosqlite's open/close plumbing, the double-checked lazy
lock, and the "warm eagerly on lifespan, but never open in a test that doesn't touch
the DB" dance — it just holds a resource and reads ``.conn``.
"""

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
"""Optional hook run once, right after the connection opens (e.g. apply a schema)."""

_DEFAULT_PRAGMAS: tuple[str, ...] = ("journal_mode=WAL",)
_CHUNK = 64
"""aiosqlite's own default `iter_chunk_size` (rows per `async for` fetch)."""

Opener = Callable[["Path"], sqlite3.Connection]


def _opened(con: sqlite3.Connection | None, schema: Schema) -> sqlite3.Connection:
    if con is None:
        message = f"{schema.name} unavailable"
        raise StoreUnavailable(message)
    return con


def _open_writable(schema: Schema, busy_ms: int, path: Path) -> sqlite3.Connection:
    # Runs in aiosqlite's worker thread: the sqlite3 connection is created there and only ever used there.
    path.parent.mkdir(parents=True, exist_ok=True)
    return _opened(open_rw(path, schema, busy_ms=busy_ms), schema)


def _open_readable(schema: Schema, busy_ms: int, path: Path) -> sqlite3.Connection:
    return _opened(open_ro(path, schema, busy_ms=busy_ms), schema)


class SqliteResource:
    """A lazily-opened aiosqlite connection with an async-CM lifecycle.

    The connection opens on the first :meth:`ensure` (or ``async with``) under an
    internal lock, applies ``pragmas`` and the optional ``on_open`` hook, then stays
    warm until :meth:`close`. Every operation is idempotent: re-entering, double-open
    and double-close are all safe.

    With a ``schema`` the open is sqlite-store's (schema gate, upgrade, WAL, integrity
    check; a schema or storage problem raises) and :meth:`transaction`, :meth:`fetchone`,
    :meth:`fetchall` and :meth:`cas_update` apply. There is ONE connection, so those
    serialize on one lock: a transaction is never interleaved with another coroutine's
    statements. Do not hold a transaction across an ``await`` of external work.
    """

    def __init__(
        self,
        db_path: Path,
        *,
        pragmas: Sequence[str] | None = None,
        on_open: OnOpen | None = None,
        schema: Schema | None = None,
        busy_ms: int = DEFAULT_BUSY_MS,
    ) -> None:
        """Configure the resource; no I/O happens until :meth:`ensure`.

        Args:
            db_path: Filesystem path to the sqlite database. Parent directories are
                created on open.
            pragmas: ``PRAGMA`` bodies applied in order on open. Default ``journal_mode=WAL``
                without a schema, none with one (sqlite-store configures the connection).
            on_open: Optional coroutine run once after open — the place to apply a
                schema or seed rows. Kept caller-side so the primitive is domain-free.
            schema: An sqlite-store :class:`~sqlite_store.Schema`; the database is opened,
                created and upgraded through it, and its ``revisioned`` tables feed
                :meth:`cas_update`.
            busy_ms: How long a locked database is waited for (with a schema).
        """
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
        """A resource that opens existing storage read-only (never creates or upgrades; a missing file raises StoreUnavailable).

        :meth:`transaction` and :meth:`cas_update` are refused by SQLite on such a connection.
        """
        resource = cls(db_path, schema=schema, busy_ms=busy_ms)
        resource._opener = partial(_open_readable, schema, busy_ms)
        return resource

    async def ensure(self) -> aiosqlite.Connection:
        """Return the open connection, opening it on first call (idempotent)."""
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
        # aiosqlite runs the connector in its worker thread (core.py `_connect`), so the sqlite3 connection is bound to that thread.
        # A connector that raises makes aiosqlite stop its thread without awaiting it (a late write to a closed loop), so a refused
        # open hands back a throwaway in-memory connection, is closed in order, and its error is raised here.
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
        """The open connection.

        Raises:
            RuntimeError: If accessed before :meth:`ensure` has opened the connection.
        """
        if self._conn is None:
            msg = "SqliteResource.conn accessed before ensure() opened the connection"
            raise RuntimeError(msg)
        return self._conn

    @asynccontextmanager
    async def transaction(self) -> AsyncGenerator[aiosqlite.Connection]:
        """``BEGIN IMMEDIATE`` … ``COMMIT`` on the one connection; roll back on any error (cancellation included).

        A second coroutine waits here until this one ends. Not re-entrant: use the yielded connection
        inside, never :meth:`fetchone`, :meth:`fetchall` or another :meth:`transaction` (they would wait for it).
        A ``sqlite3.DatabaseError`` evicts the connection, so the next use reopens (and re-checks) the file.
        """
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
        """One row or None, waiting for any running transaction (so it never reads uncommitted rows)."""
        rows = await self.fetchall(sql, parameters)
        return rows[0] if rows else None

    async def fetchall(self, sql: str, parameters: Sequence[SqlValue] = ()) -> list[tuple[object, ...]]:
        """All rows, waiting for any running transaction."""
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
        """`sqlite_store.cas_update` (composite key, extra condition) inside a :meth:`transaction` on this schema's revisioned tables.

        Raises ValueError outside a transaction, without a schema, or for an unrevisioned table.
        """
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
        """Close the connection if open; a no-op otherwise (idempotent)."""
        if self._conn is None:
            return
        async with self._lock:
            if self._conn is not None:
                await self._conn.close()
                self._conn = None

    async def __aenter__(self) -> Self:
        """Enter the context, opening the connection eagerly."""
        await self.ensure()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Exit the context, closing the connection."""
        await self.close()


__all__ = ("OnOpen", "SqliteResource", "StoreUnavailable")
