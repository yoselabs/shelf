from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    import aiosqlite

EXPIRES = "expires_at"

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True, slots=True)
class Entry:
    values: tuple[object, ...]
    stamped: int
    expires_at: int


def _identifier(kind: str, name: str) -> str:
    if not _IDENTIFIER.fullmatch(name):
        msg = f"{kind} {name!r} is not a plain sql identifier"
        raise ValueError(msg)
    return name


class TtlTable:
    def __init__(
        self,
        *,
        name: str,
        keys: Sequence[str],
        values: Sequence[str],
        stamped: str,
        schema: str,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if not keys:
            msg = "a TTL table needs at least one key column"
            raise ValueError(msg)
        self._name = _identifier("table", name)
        self._keys = tuple(_identifier("key column", k) for k in keys)
        self._values = tuple(_identifier("value column", v) for v in values)
        self._stamped = _identifier("stamp column", stamped)
        self._schema = schema
        self._clock = clock
        columns = (*self._keys, *self._values, self._stamped, EXPIRES)
        where = " AND ".join(f"{k}=?" for k in self._keys)
        read = ", ".join((*self._values, self._stamped, EXPIRES))
        self._select = f"SELECT {read} FROM {self._name} WHERE {where} LIMIT 1"
        self._insert = f"INSERT OR REPLACE INTO {self._name} ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})"
        self._delete_expired = f"DELETE FROM {self._name} WHERE {EXPIRES} <= ?"
        self._count = f"SELECT COUNT(*) FROM {self._name}"
        self._required = frozenset(columns)

    async def ensure(self, conn: aiosqlite.Connection) -> None:
        await conn.executescript(self._schema)
        await conn.commit()
        async with conn.execute(f"PRAGMA table_info({self._name})") as cursor:
            present = {str(row[1]) for row in await cursor.fetchall()}
        missing = sorted(self._required - present)
        if missing:
            msg = f"table {self._name} lacks declared columns {missing}"
            raise ValueError(msg)

    async def get(self, conn: aiosqlite.Connection, key: Sequence[object]) -> Entry | None:
        self._check_key(key)
        now = int(self._clock())
        async with conn.execute(self._select, tuple(key)) as cursor:
            record = await cursor.fetchone()
        if record is None:
            return None
        if int(record[-1]) <= now:
            await self._evict(conn, now)
            return None
        return Entry(values=tuple(record[: len(self._values)]), stamped=int(record[-2]), expires_at=int(record[-1]))

    async def put(self, conn: aiosqlite.Connection, key: Sequence[object], values: Sequence[object], *, ttl_s: int) -> None:
        self._check_key(key)
        if len(values) != len(self._values):
            msg = f"table {self._name} takes {len(self._values)} values, got {len(values)}"
            raise ValueError(msg)
        now = int(self._clock())
        await conn.execute(self._insert, (*key, *values, now, now + ttl_s))
        await conn.commit()

    async def evict_expired(self, conn: aiosqlite.Connection) -> int:
        return await self._evict(conn, int(self._clock()))

    async def count(self, conn: aiosqlite.Connection) -> int:
        async with conn.execute(self._count) as cursor:
            record = await cursor.fetchone()
        return int(record[0]) if record else 0

    async def _evict(self, conn: aiosqlite.Connection, now: int) -> int:
        cursor = await conn.execute(self._delete_expired, (now,))
        await conn.commit()
        return cursor.rowcount or 0

    def _check_key(self, key: Sequence[object]) -> None:
        if len(key) != len(self._keys):
            msg = f"table {self._name} has a {len(self._keys)}-column key, got {len(key)}"
            raise ValueError(msg)


__all__ = ["EXPIRES", "Entry", "TtlTable"]
