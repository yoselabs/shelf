from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

import sqlite_sidecar

if TYPE_CHECKING:
    from collections.abc import Callable

_MINT = object()


class FencedError(Exception):
    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


@dataclass(frozen=True, slots=True)
class Claim:
    key: str
    actor: str
    generation: int
    is_offline: bool
    _mint: object

    def __post_init__(self) -> None:
        if self._mint is not _MINT:
            message = "a Claim comes from Fence.take or Fence.offline, never by hand"
            raise TypeError(message)


class Generations(Protocol):
    def read(self, key: str) -> int | None: ...

    def bump(self, key: str) -> int: ...


class SqliteGenerations:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        conn.execute("CREATE TABLE IF NOT EXISTS fence (key TEXT PRIMARY KEY, gen INTEGER NOT NULL) WITHOUT ROWID")

    def read(self, key: str) -> int | None:
        row = self._conn.execute("SELECT gen FROM fence WHERE key = ?", (key,)).fetchone()
        return None if row is None else int(row[0])

    def bump(self, key: str) -> int:
        with sqlite_sidecar.transaction(self._conn):
            row = self._conn.execute(
                "INSERT INTO fence (key, gen) VALUES (?, 1) ON CONFLICT (key) DO UPDATE SET gen = gen + 1 RETURNING gen",
                (key,),
            ).fetchone()
        return int(row[0])


class Fence:
    def __init__(self, store: Generations) -> None:
        self._store = store

    def take(self, key: str, actor: str) -> Claim:
        return Claim(key, actor, self._store.bump(key), is_offline=False, _mint=_MINT)

    @staticmethod
    def offline(key: str, actor: str) -> Claim:
        return Claim(key, actor, 0, is_offline=True, _mint=_MINT)

    def stale(self, claim: Claim) -> str:
        if claim.is_offline:
            return ""
        try:
            current = self._store.read(claim.key)
        except (sqlite3.Error, OSError) as exc:
            return f"the fence store cannot be read ({exc}); refused until it answers"
        if current is None or current == claim.generation:
            return ""
        return f"{claim.actor} holds generation {claim.generation} of {claim.key}; generation {current} has been taken since"

    def check(self, claim: Claim) -> None:
        if why := self.stale(claim):
            raise FencedError(why)


def connect(path: str | Callable[[], sqlite3.Connection]) -> Fence:
    conn = sqlite_sidecar.connect(path) if isinstance(path, str) else path()
    return Fence(SqliteGenerations(conn))


__all__ = ["Claim", "Fence", "FencedError", "Generations", "SqliteGenerations", "connect"]
