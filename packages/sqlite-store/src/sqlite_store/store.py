"""Conservative SQLite-on-disk opens parameterized by an application's schema."""

from __future__ import annotations

import os
import sqlite3
import time
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, TypeAlias

from sqlite_sidecar import is_busy, transaction

from sqlite_store.cas import cas_update
from sqlite_store.connection import StoreConnection
from sqlite_store.connections import SharedConnections
from sqlite_store.filesystem import filesystem_allowed
from sqlite_store.migrate import SchemaError, upgrade
from sqlite_store.quarantine import quarantine_if_needed
from sqlite_store.schema_gate import create_statements, ddl_digest, missing_tables

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

    from sqlite_store.cas import SqlValue
    from sqlite_store.migrate import Step

Identity: TypeAlias = tuple[int, Path, int, int]

DEFAULT_BUSY_MS = 5000


@dataclass(frozen=True)
class Schema:
    """Application-owned DDL and upgrades, with no triggers or embedded semicolons.

    Steps are keyed by the version upgraded FROM and must not end transactions.
    Extra checks are SQL queries returning exactly one row containing 'ok'.
    Quarantine is opt-in for obsolete derived data, never authoritative data.
    A read-only open accepts versions `read_from`..`version` and never upgrades.
    `pinned_digest` (optional) is the sha256 of `ddl` recorded for this `version`: a DDL edit without a
    version bump makes constructing the Schema raise SchemaError (a pin table lives in the consumer).
    `required_tables` (opt-in) makes an open of a same-version file refuse one that lacks a table `ddl` creates.
    """

    version: int
    ddl: str
    steps: dict[int, Step]
    name: str = "database"
    revisioned: frozenset[str] = frozenset()
    quarantine_versions: frozenset[int] = frozenset()
    checks: tuple[str, ...] = ()
    read_from: int | None = None  # the oldest version a read-only open accepts as is; None: only `version`
    pinned_digest: str | None = None
    required_tables: bool = False

    def __post_init__(self) -> None:
        if self.pinned_digest is not None and self.pinned_digest != self.ddl_digest:
            message = f"{self.name} DDL changed without a schema version bump (v{self.version}): bump the version and pin the new digest"
            raise SchemaError(message)

    @property
    def ddl_digest(self) -> str:
        """The sha256 hex of `ddl`, to pin per version."""
        return ddl_digest(self.ddl)


def _journal_mode(con: sqlite3.Connection, *, readonly: bool, busy_ms: int = DEFAULT_BUSY_MS) -> str:
    # SQLite ignores busy_timeout while switching journal mode on a fresh file.
    deadline = time.monotonic() + busy_ms / 1000
    while True:
        try:
            row = con.execute("PRAGMA journal_mode").fetchone()
            if not readonly and row and str(row[0]).lower() != "wal":
                row = con.execute("PRAGMA journal_mode=WAL").fetchone()
        except sqlite3.OperationalError as error:
            if not is_busy(error) or time.monotonic() >= deadline:
                raise
            time.sleep(0.01)
        else:
            return str(row[0]).lower() if row else ""


def _configure(con: sqlite3.Connection, *, readonly: bool, busy_ms: int = DEFAULT_BUSY_MS) -> None:
    if _journal_mode(con, readonly=readonly, busy_ms=busy_ms) != "wal":
        message = "WAL unavailable"
        raise sqlite3.DatabaseError(message)
    con.execute("PRAGMA synchronous=NORMAL")
    con.execute("PRAGMA foreign_keys=ON")


def _validate_version(version: int, schema: Schema, *, readonly: bool) -> None:
    if version > schema.version:
        message = f"{schema.name} is schema v{version}, this code knows v{schema.version}: update it"
        raise SchemaError(message)
    if readonly and version < (schema.version if schema.read_from is None else schema.read_from):
        message = f"{schema.name} is schema v{version}, this code knows v{schema.version}: the writer has not upgraded it yet"
        raise SchemaError(message)


def _schema_ready(con: sqlite3.Connection, schema: Schema, version: int, *, readonly: bool) -> bool:
    created = False
    if version == 0 and not readonly:
        with transaction(con):
            version = int(con.execute("PRAGMA user_version").fetchone()[0])
            empty = con.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone() is None
            if version == 0 and empty:
                # executescript would commit first, breaking atomic creation.
                for statement in create_statements(schema.ddl):
                    con.execute(statement)
                con.execute(f"PRAGMA user_version={schema.version}")
                version = schema.version
                created = True
    _validate_version(version, schema, readonly=readonly)
    if version == 0 and version != schema.version:
        message = "unsupported schema version"
        raise sqlite3.DatabaseError(message)
    if version < schema.version and not readonly:
        upgrade(con, schema.steps, version, schema.version, name=schema.name)
        version = schema.version
    if schema.required_tables and version == schema.version:
        missing = missing_tables(con, schema.ddl)
        if missing:
            message = f"{schema.name} is missing required tables: {', '.join(sorted(missing))}"
            raise SchemaError(message)
    return created


def _check_integrity(
    con: sqlite3.Connection,
    target: Path,
    schema: Schema,
    checked: set[Identity],
    *,
    created: bool,
    readonly: bool,
) -> None:
    if readonly:
        return
    stat = target.stat()
    identity = (os.getpid(), target, stat.st_dev, stat.st_ino)
    if created or identity not in checked:
        for statement in ("PRAGMA quick_check", *schema.checks):
            if con.execute(statement).fetchall() != [("ok",)]:
                message = "integrity check failed"
                raise sqlite3.DatabaseError(message)
        checked.add(identity)


def _open(
    path: str | os.PathLike[str],
    schema: Schema,
    checked: set[Identity],
    *,
    readonly: bool,
    shared: bool = False,
    busy_ms: int = DEFAULT_BUSY_MS,
) -> sqlite3.Connection | None:
    con = None
    try:
        resolved = Path(path).resolve()
        if not filesystem_allowed(resolved.parent):
            return None
        address = f"{resolved.as_uri()}?mode=ro" if readonly else os.fspath(path)
        con = sqlite3.connect(address, uri=readonly, isolation_level=None, timeout=busy_ms / 1000, check_same_thread=not shared)
        version = int(con.execute("PRAGMA user_version").fetchone()[0])
        if readonly and version == 0:
            if con.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone() is None:
                # A file a writer has created but not yet initialised is not there yet, the same as a missing file.
                con.close()
                return None
            # The creator's DDL and user_version commit together, so a non-empty schema means the first read is stale: decide on this one.
            version = int(con.execute("PRAGMA user_version").fetchone()[0])
        _validate_version(version, schema, readonly=readonly)
        if not readonly and version < schema.version and version in schema.quarantine_versions:
            con.close()
            quarantine_if_needed(resolved, schema.quarantine_versions)
            con = sqlite3.connect(address, isolation_level=None, timeout=busy_ms / 1000, check_same_thread=not shared)
            version = int(con.execute("PRAGMA user_version").fetchone()[0])
        con.execute(f"PRAGMA busy_timeout={busy_ms}")
        _configure(con, readonly=readonly, busy_ms=busy_ms)
        created = _schema_ready(con, schema, version, readonly=readonly)
        _check_integrity(con, resolved, schema, checked, created=created, readonly=readonly)
    except (sqlite3.Error, OSError, ValueError, RuntimeError) as error:
        if con is not None:
            with suppress(sqlite3.Error):
                con.close()
        if isinstance(error, SchemaError):
            raise
        return None
    else:
        return con


_CHECKED: set[Identity] = set()


def _busy(busy_ms: int) -> int:
    if isinstance(busy_ms, bool) or not isinstance(busy_ms, int) or busy_ms < 0:
        message = "busy_ms must be a non-negative integer"
        raise ValueError(message)
    return busy_ms


def open_rw(path: str | os.PathLike[str], schema: Schema, *, busy_ms: int = DEFAULT_BUSY_MS) -> sqlite3.Connection | None:
    """Open or create WAL storage; schema errors raise, unavailable storage is None.

    `busy_ms` is how long a locked database is waited for (default 5000).
    """
    return _open(path, schema, _CHECKED, readonly=False, busy_ms=_busy(busy_ms))


def open_ro(path: str | os.PathLike[str], schema: Schema, *, busy_ms: int = DEFAULT_BUSY_MS) -> sqlite3.Connection | None:
    """Open compatible existing WAL storage read-only, without an integrity check."""
    return _open(path, schema, _CHECKED, readonly=True, busy_ms=_busy(busy_ms))


class Store:
    """One schema with its own shared writers and writable integrity-check cache."""

    def __init__(self, schema: Schema) -> None:
        self.schema = schema
        self._shared = SharedConnections()
        self._checked: set[Identity] = set()

    def _open(
        self, path: str | os.PathLike[str], *, readonly: bool, shared: bool = False, busy_ms: int = DEFAULT_BUSY_MS
    ) -> sqlite3.Connection | None:
        return _open(path, self.schema, self._checked, readonly=readonly, shared=shared, busy_ms=_busy(busy_ms))

    def open_rw(self, path: str | os.PathLike[str], *, busy_ms: int = DEFAULT_BUSY_MS) -> sqlite3.Connection | None:
        return self._open(path, readonly=False, busy_ms=busy_ms)

    def open_ro(self, path: str | os.PathLike[str], *, busy_ms: int = DEFAULT_BUSY_MS) -> sqlite3.Connection | None:
        return self._open(path, readonly=True, busy_ms=busy_ms)

    def shared_rw(self, path: str | os.PathLike[str], *, busy_ms: int = DEFAULT_BUSY_MS) -> sqlite3.Connection | None:
        """Reuse this thread's idle writer only while its PID and file identity match.

        Every call sets the returned connection's lock wait to `busy_ms`, so a caller that needs a
        short wait (a registration write) states it per call and the next call restores the default.
        """
        con = self._shared.get(path, lambda target: self._open(target, readonly=False, shared=True))
        if con is not None:
            con.execute(f"PRAGMA busy_timeout={_busy(busy_ms)}")
        return con

    def connection(self, path: str | os.PathLike[str], *, busy_ms: int = DEFAULT_BUSY_MS) -> StoreConnection:
        """A `StoreConnection` over this store's shared writer for `path` (schema version checked per use)."""
        return StoreConnection(lambda: self.shared_rw(path, busy_ms=busy_ms), self.schema.version, self.begin_immediate, self.schema.name)

    def close_shared(self) -> None:
        """Close all this process's cached writers after their operations stop."""
        self._shared.close()

    @contextmanager
    def begin_immediate(self, con: sqlite3.Connection) -> Generator[None]:
        """Commit or roll back; evict a cached writer on any SQLite DatabaseError."""
        try:
            with transaction(con):
                yield
        except sqlite3.DatabaseError:
            self._shared.discard(con)
            raise

    def cas_update(
        self,
        con: sqlite3.Connection,
        table: str,
        key_col: str | Sequence[str],
        key: SqlValue | Sequence[SqlValue],
        rev: int,
        *,
        where: str | None = None,
        where_args: Sequence[SqlValue] = (),
        **cols: SqlValue,
    ) -> bool:
        """`sqlite_store.cas_update` with this schema's revisioned tables."""
        return cas_update(con, table, key_col, key, rev, revisioned=self.schema.revisioned, where=where, where_args=where_args, **cols)
