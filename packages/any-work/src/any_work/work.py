from __future__ import annotations

import json
import random
import time
from dataclasses import dataclass, field
from itertools import starmap
from pathlib import Path
from typing import TYPE_CHECKING, Self, assert_never

from any_lease import Held, Leases
from sqlite_store import Store

from any_work.model import (
    AlreadyFinal,
    Cancelled,
    CancelRequested,
    Enqueued,
    Failure,
    Item,
    Kind,
    Progress,
    RetryRow,
    Row,
    State,
    Status,
    UnknownKey,
    UnknownPolicyError,
)
from any_work.retry import Exponential, RetryPolicy
from any_work.schema import SCHEMA

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Callable, Iterable, Iterator, Mapping

_ROW_SQL = "SELECT key, kind, status, attempts, last_error, priority, next_try_at, cancel_requested FROM work"
_CHUNK = 500
_PAGE = 64
_LOCK_LABEL = "any-work"
_DEFAULT_RETRY = Exponential()


def _chunks(keys: list[str]) -> Iterator[list[str]]:
    for start in range(0, len(keys), _CHUNK):
        yield keys[start : start + _CHUNK]


def _marks(keys: list[str]) -> str:
    return ",".join("?" * len(keys))


@dataclass
class Claimed:
    key: str
    kind: str
    payload: object
    attempts: int
    _work: Work = field(repr=False)
    _held: Held = field(repr=False)
    finished: bool = False

    def finish(self, failure: Failure | None = None) -> None:
        if self.finished:
            message = f"{self.key!r} is already finished"
            raise RuntimeError(message)
        try:
            self._work.record(self.key, failure)
            self.finished = True
        finally:
            self._held.release()

    def finish_cancelled(self) -> None:
        if self.finished:
            message = f"{self.key!r} is already finished"
            raise RuntimeError(message)
        try:
            self._work.record_cancelled(self.key)
            self.finished = True
        finally:
            self._held.release()

    def cancel_requested(self) -> bool:
        return self._work.cancel_requested(self.key)

    def release(self) -> None:
        self._held.release()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()


class Work:
    def __init__(
        self,
        db_path: Path,
        lease_root: Path,
        *,
        clock: Callable[[], float] = time.time,
        rand: Callable[[], float] = random.random,
        retry: RetryPolicy = _DEFAULT_RETRY,
        kind_retry: Mapping[str, RetryPolicy] | None = None,
        policies: Mapping[str, RetryPolicy] | None = None,
    ) -> None:
        self._store = Store(SCHEMA)
        con = self._store.open_rw(db_path)
        if con is None:
            message = f"work table unavailable at {db_path}"
            raise OSError(message)
        self._con: sqlite3.Connection = con
        self._leases = Leases(Path(lease_root))
        self.clock = clock
        self._rand = rand
        self._retry = retry
        self._kind_retry = dict(kind_retry or {})
        self._policies = dict(policies or {})

    def close(self) -> None:
        self._con.close()

    def add(self, items: Iterable[Item]) -> int:
        return self.enqueue(items).new

    def enqueue(self, items: Iterable[Item], *, bump: bool = False) -> Enqueued:
        now = self.clock()
        given = list(items)
        for item in given:
            if item.retry is not None and item.retry not in self._policies:
                message = f"{item.key!r} names retry policy {item.retry!r}, which this table was not built with"
                raise UnknownPolicyError(message)
        keys = list(dict.fromkeys(i.key for i in given))
        rows = [(i.key, i.kind, now, i.priority, json.dumps(i.payload), i.retry) for i in given]
        with self._store.begin_immediate(self._con):
            existing: set[str] = set()
            for chunk in _chunks(keys):
                found = self._con.execute(f"SELECT key FROM work WHERE key IN ({_marks(chunk)})", chunk)  # noqa: S608
                existing.update(k for (k,) in found)
            before = self._con.total_changes
            self._con.executemany(
                "INSERT OR IGNORE INTO work (key, kind, status, next_try_at, priority, payload, retry) "
                "VALUES (?, ?, 'pending', ?, ?, ?, ?)",
                rows,
            )
            new = self._con.total_changes - before
            bumped = 0
            if bump:
                for item in given:
                    if item.key in existing:
                        bumped += self._bump(item.key, item.priority)
            states: dict[str, int] = {}
            for chunk in _chunks(keys):
                for status, n in self._con.execute(
                    f"SELECT status, COUNT(*) FROM work WHERE key IN ({_marks(chunk)}) GROUP BY status",  # noqa: S608
                    chunk,
                ):
                    states[status] = states.get(status, 0) + n
            return Enqueued(new=new, existing=len(keys) - new, bumped=bumped, states=states)

    def bump(self, keys: Iterable[str], priority: int = 0) -> int:
        with self._store.begin_immediate(self._con):
            return sum(self._bump(k, priority) for k in dict.fromkeys(keys))

    def _bump(self, key: str, priority: int) -> int:
        sql = "UPDATE work SET priority = ? WHERE key = ? AND status = 'pending' AND priority > ?"
        return self._con.execute(sql, (priority, key, priority)).rowcount

    def claim(self, kind: str | None = None) -> Claimed | None:
        now = self.clock()
        after: tuple[int, float, int] = (-(2**62), float("-inf"), 0)
        while True:
            page = self._due(now, kind, after)
            for key, *_ in page:
                held = self._leases.try_claim(key, label=_LOCK_LABEL)
                if held is None:
                    continue
                row = self._con.execute(
                    "SELECT kind, attempts, payload, cancel_requested FROM work WHERE key = ? AND status = 'pending' AND next_try_at <= ?",
                    (key, now),
                ).fetchone()
                if row is None:
                    held.release()
                    continue
                if row[3]:
                    self._cancel_unheld(key)
                    held.release()
                    continue
                return Claimed(key, row[0], json.loads(row[2]), row[1], self, held)
            if len(page) < _PAGE:
                return None
            after = page[-1][1:]

    def _due(self, now: float, kind: str | None, after: tuple[int, float, int]) -> list[tuple[str, int, float, int]]:
        where, args = ("AND kind = ?", (kind,)) if kind is not None else ("", ())
        rows = self._con.execute(
            "SELECT key, priority, next_try_at, rowid FROM work "  # noqa: S608
            f"WHERE status = 'pending' AND next_try_at <= ? {where} AND (priority, next_try_at, rowid) > (?, ?, ?) "
            "ORDER BY priority, next_try_at, rowid LIMIT ?",
            (now, *args, *after, _PAGE),
        )
        return [(r[0], r[1], r[2], r[3]) for r in rows]

    def record(self, key: str, failure: Failure | None) -> None:
        with self._store.begin_immediate(self._con):
            attempts, kind, retry, requested = self._row_for_record(key)
            if failure is None:
                self._con.execute("UPDATE work SET status = 'done', attempts = ? WHERE key = ?", (attempts + 1, key))
                return
            if requested:
                status, next_try_at = Status.CANCELLED, None
            else:
                status, next_try_at = self._next(failure.kind, kind, retry, attempts)
            self._con.execute(
                "UPDATE work SET status = ?, attempts = ?, last_error = ?, fp = ?, next_try_at = COALESCE(?, next_try_at) WHERE key = ?",
                (status, attempts + 1, failure.error, failure.fp, next_try_at, key),
            )

    def record_cancelled(self, key: str) -> None:
        with self._store.begin_immediate(self._con):
            attempts = self._row_for_record(key)[0]
            self._con.execute("UPDATE work SET status = 'cancelled', attempts = ? WHERE key = ?", (attempts + 1, key))

    def _row_for_record(self, key: str) -> tuple[int, str, str | None, bool]:
        found = self._con.execute("SELECT attempts, kind, retry, cancel_requested FROM work WHERE key = ?", (key,)).fetchone()
        if found is None:
            message = f"no row for {key!r}"
            raise KeyError(message)
        return int(found[0]), found[1], found[2], bool(found[3])

    def _next(self, failure: Kind, kind: str, retry: str | None, attempts: int) -> tuple[Status, float | None]:
        match failure:
            case Kind.PERMANENT:
                return Status.PERMANENT, None
            case Kind.TRANSIENT | Kind.UNKNOWN:
                delay = self._policy(kind, retry).delay(attempts + 1, self._rand)
                if delay is None:
                    return Status.QUARANTINED, None
                return Status.PENDING, self.clock() + delay
            case _:
                assert_never(failure)

    def _policy(self, kind: str, retry: str | None) -> RetryPolicy:
        if retry is None:
            return self._kind_retry.get(kind, self._retry)
        try:
            return self._policies[retry]
        except KeyError:
            message = f"a row names retry policy {retry!r}, which this table was not built with"
            raise UnknownPolicyError(message) from None

    def cancel_key(self, key: str) -> Cancelled | CancelRequested | UnknownKey | AlreadyFinal:
        held = self._leases.try_claim(key, label=_LOCK_LABEL)
        try:
            with self._store.begin_immediate(self._con):
                found = self._con.execute("SELECT status FROM work WHERE key = ?", (key,)).fetchone()
                if found is None:
                    return UnknownKey(key)
                status = Status(found[0])
                if status is not Status.PENDING:
                    return AlreadyFinal(key, status)
                if held is not None:
                    self._con.execute("UPDATE work SET status = 'cancelled' WHERE key = ?", (key,))
                    return Cancelled(key)
                self._con.execute("UPDATE work SET cancel_requested = 1 WHERE key = ?", (key,))
                return CancelRequested(key)
        finally:
            if held is not None:
                held.release()

    def _cancel_unheld(self, key: str) -> None:
        with self._store.begin_immediate(self._con):
            self._con.execute("UPDATE work SET status = 'cancelled' WHERE key = ? AND status = 'pending'", (key,))

    def cancel_requested(self, key: str) -> bool:
        found = self._con.execute("SELECT cancel_requested FROM work WHERE key = ?", (key,)).fetchone()
        return found is not None and bool(found[0])

    def state(self, key: str) -> Row | None:
        found = self._con.execute(f"{_ROW_SQL} WHERE key = ?", (key,)).fetchone()
        return None if found is None else self._row(found)

    def rows(self, kind: str | None = None, *, limit: int | None = None) -> list[Row]:
        where, args = ("WHERE kind = ?", (kind,)) if kind is not None else ("", ())
        cap = "" if limit is None else f"LIMIT {limit}"
        found = self._con.execute(f"{_ROW_SQL} {where} ORDER BY priority, rowid {cap}", args)
        return [self._row(r) for r in found]

    def _row(self, r: tuple[str, str, str, int, str | None, int, float, int]) -> Row:
        state = State(r[2])
        if state is State.PENDING:
            held = self._leases.try_claim(r[0], label=_LOCK_LABEL)
            if held is None:
                state = State.CLAIMED
            else:
                held.release()
        return Row(r[0], r[1], state, r[3], r[4], r[5], r[6], bool(r[7]))

    def progress(self) -> Progress:
        by_status = dict.fromkeys(Status, 0)
        by_kind: dict[str, dict[Status, int]] = {}
        for kind, status, n in self._con.execute("SELECT kind, status, COUNT(*) FROM work GROUP BY kind, status"):
            by_status[Status(status)] += n
            by_kind.setdefault(kind, dict.fromkeys(Status, 0))[Status(status)] = n
        return Progress(by_status, by_kind)

    def retry_view(self) -> list[RetryRow]:
        rows = self._con.execute(
            "SELECT key, kind, attempts, last_error, next_try_at FROM work "
            "WHERE status = 'pending' AND attempts > 0 ORDER BY next_try_at, rowid"
        )
        return list(starmap(RetryRow, rows))
