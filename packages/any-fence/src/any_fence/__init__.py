"""Prove that a writer is still the newest holder of a key, so a run whose turn has passed cannot write."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

import sqlite_sidecar

if TYPE_CHECKING:
    from collections.abc import Callable

_MINT = object()


class FencedError(Exception):
    """The claim is not the newest, or the store could not say; ``why`` tells which."""

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


@dataclass(frozen=True, slots=True)
class Claim:
    """A holder's proof of its turn; only :meth:`Fence.take` and :meth:`Fence.offline` make one."""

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
    """Where the counters live: any store with an atomic bump and a read."""

    def read(self, key: str) -> int | None:
        """The current generation, or ``None`` when the key has none."""
        ...

    def bump(self, key: str) -> int:
        """Advance the generation by one, atomically, and return the new value."""
        ...


class SqliteGenerations:
    """Generations in a ``fence(key, gen)`` table; the bump is one ``UPDATE ... RETURNING`` in an immediate transaction."""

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
    """Takes claims against a :class:`Generations` store and refuses the ones a later take has passed."""

    def __init__(self, store: Generations) -> None:
        self._store = store

    def take(self, key: str, actor: str) -> Claim:
        """Become the newest holder of ``key``: every earlier claim on it is fenced from now on."""
        return Claim(key, actor, self._store.bump(key), is_offline=False, _mint=_MINT)

    @staticmethod
    def offline(key: str, actor: str) -> Claim:
        """A claim that refuses nothing and reads no store: a dry run or a test."""
        return Claim(key, actor, 0, is_offline=True, _mint=_MINT)

    def stale(self, claim: Claim) -> str:
        """Why ``claim`` may not write, or ``""`` when it may.

        A store that cannot be read refuses (fails closed). A key the store has no generation for is not refused.
        """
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
        """Raise :class:`FencedError` unless ``claim`` may write."""
        if why := self.stale(claim):
            raise FencedError(why)


def connect(path: str | Callable[[], sqlite3.Connection]) -> Fence:
    """A :class:`Fence` over a SQLite file (opened through sqlite-sidecar) or over a connection factory."""
    conn = sqlite_sidecar.connect(path) if isinstance(path, str) else path()
    return Fence(SqliteGenerations(conn))


__all__ = ["Claim", "Fence", "FencedError", "Generations", "SqliteGenerations", "connect"]
