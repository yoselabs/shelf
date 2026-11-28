"""The work table: one SQLite file for the rows, one flock per key for who is working it."""

from __future__ import annotations

import json
import random
import time
from dataclasses import dataclass, field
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
_CHUNK = 500  # keys per IN (...) list: far below SQLite's bound-variable limit
_PAGE = 64  # candidates read per scan; a held key is skipped, so a page may be all held
_LOCK_LABEL = "any-work"
_DEFAULT_RETRY = Exponential()


def _chunks(keys: list[str]) -> Iterator[list[str]]:
    for start in range(0, len(keys), _CHUNK):
        yield keys[start : start + _CHUNK]


def _marks(keys: list[str]) -> str:
    return ",".join("?" * len(keys))


@dataclass
class Claimed:
    """One key this process holds. Call :meth:`finish`; leaving the ``with`` block or dying first keeps the row pending."""

    key: str
    kind: str
    payload: object
    attempts: int
    _work: Work = field(repr=False)
    _held: Held = field(repr=False)
    finished: bool = False

    def finish(self, failure: Failure | None = None) -> None:
        """Record the outcome (``failure``, or ok when None), then release the key.

        The row is written before the flock goes, so the next claimer sees it.
        """
        if self.finished:
            message = f"{self.key!r} is already finished"
            raise RuntimeError(message)
        try:
            self._work.record(self.key, failure)
            self.finished = True
        finally:
            self._held.release()

    def finish_cancelled(self) -> None:
        """End the key as ``cancelled`` (its handler was stopped on request), then release it."""
        if self.finished:
            message = f"{self.key!r} is already finished"
            raise RuntimeError(message)
        try:
            self._work.record_cancelled(self.key)
            self.finished = True
        finally:
            self._held.release()

    def cancel_requested(self) -> bool:
        """True once any process has asked to cancel this key; the owner stops its handler and calls :meth:`finish_cancelled`."""
        return self._work.cancel_requested(self.key)

    def release(self) -> None:
        self._held.release()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()


class Work:
    """The table at ``db_path``; liveness is a per-key flock under ``lease_root``. One host, any number of processes.

    ``clock`` is wall time (processes must agree). A transient or unknown failure asks the row's :class:`RetryPolicy` for the delay
    to the next try, or quarantines the row. The policy is the item's ``retry`` name in ``policies``, else the policy for the
    item's kind in ``kind_retry``, else ``retry``. ``rand`` feeds the policy's jitter.
    """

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
        """Insert items that are not there yet and return how many were new. An existing key is left exactly as it is.

        A feeder should call :meth:`enqueue`, whose return value says what happened to each key.
        """
        return self.enqueue(items).new

    def enqueue(self, items: Iterable[Item], *, bump: bool = False) -> Enqueued:
        """Insert items that are not there yet, in one transaction, and say what happened.

        An existing key keeps its payload, kind and status. With ``bump`` an existing pending row moves to the item's priority when
        that is more urgent (see :meth:`bump`). The result counts new, existing and bumped keys and the final status of every given key.
        """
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
                found = self._con.execute(f"SELECT key FROM work WHERE key IN ({_marks(chunk)})", chunk)  # noqa: S608 - only '?' marks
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
                    f"SELECT status, COUNT(*) FROM work WHERE key IN ({_marks(chunk)}) GROUP BY status",  # noqa: S608 - only '?' marks
                    chunk,
                ):
                    states[status] = states.get(status, 0) + n
            return Enqueued(new=new, existing=len(keys) - new, bumped=bumped, states=states)

    def bump(self, keys: Iterable[str], priority: int = 0) -> int:
        """Move pending rows to ``priority`` when it is more urgent than theirs; return how many moved.

        A done, permanent or quarantined row, a row already at or more urgent than ``priority`` (lower is more urgent) and an unknown key
        are untouched.
        """
        with self._store.begin_immediate(self._con):
            return sum(self._bump(k, priority) for k in dict.fromkeys(keys))

    def _bump(self, key: str, priority: int) -> int:
        sql = "UPDATE work SET priority = ? WHERE key = ? AND status = 'pending' AND priority > ?"
        return self._con.execute(sql, (priority, key, priority)).rowcount

    def claim(self, kind: str | None = None) -> Claimed | None:
        """The next due pending item (priority, then due time, then insertion) whose key no other process holds, or None."""
        now = self.clock()
        after: tuple[int, float, int] = (-(2**62), float("-inf"), 0)
        while True:
            page = self._due(now, kind, after)
            for key, *_ in page:
                held = self._leases.try_claim(key, label=_LOCK_LABEL)
                if held is None:
                    continue
                # Re-read under the flock: the previous holder may have finished the row between our scan and our claim.
                row = self._con.execute(
                    "SELECT kind, attempts, payload, cancel_requested FROM work WHERE key = ? AND status = 'pending' AND next_try_at <= ?",
                    (key, now),
                ).fetchone()
                if row is None:
                    held.release()
                    continue
                if row[3]:  # asked to cancel while its previous owner held it, and that owner died before acting
                    self._cancel_unheld(key)
                    held.release()
                    continue
                return Claimed(key, row[0], json.loads(row[2]), row[1], self, held)
            if len(page) < _PAGE:
                return None
            after = page[-1][1:]

    def _due(self, now: float, kind: str | None, after: tuple[int, float, int]) -> list[tuple[str, int, float, int]]:
        # Keyset paging on the order key: concurrent finishes shift rows, and an offset would skip some.
        where, args = ("AND kind = ?", (kind,)) if kind is not None else ("", ())
        rows = self._con.execute(
            "SELECT key, priority, next_try_at, rowid FROM work "  # noqa: S608 - the only interpolated text is a constant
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
            if requested:  # a failure after a cancel request is the cancel, never a retry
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
                # Unknown is never permanent: a guessed class must not end an item for good.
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
        """Cancel a key. Safe from any process, at any time.

        A pending key nobody is working becomes ``cancelled`` for good. A key some process is working records the request in the
        table: its owner stops the handler and the key ends ``cancelled`` (see :func:`any_work.drain`). A key that already ended is
        ``AlreadyFinal`` (cancelling twice is that too), an unknown one ``UnknownKey``.
        """
        held = self._leases.try_claim(key, label=_LOCK_LABEL)  # got it: nobody is working the key, and nobody can start while we hold it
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
        """The live view of one key, or None for an unknown key. ``CLAIMED`` is the flock, read now, never stored."""
        found = self._con.execute(f"{_ROW_SQL} WHERE key = ?", (key,)).fetchone()
        return None if found is None else self._row(found)

    def rows(self, kind: str | None = None, *, limit: int | None = None) -> list[Row]:
        """Live view of every key (or of one kind) for a status page: priority, then insertion order."""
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
        """Pending rows that have failed at least once, soonest retry first."""
        rows = self._con.execute(
            "SELECT key, kind, attempts, last_error, next_try_at FROM work "
            "WHERE status = 'pending' AND attempts > 0 ORDER BY next_try_at, rowid"
        )
        return [RetryRow(*r) for r in rows]
