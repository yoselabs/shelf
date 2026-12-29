from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from itertools import count
from pathlib import Path
from time import monotonic, sleep
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    import threading
    from collections.abc import Callable, Generator, Mapping

_DAMAGE_CODES = frozenset({sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB})

_BUSY_CODES = frozenset({sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED})

_COMPANIONS = ("-wal", "-shm")

_TEXT_FORMAT = "%Y-%m-%d %H:%M:%S.%f"

_savepoints = count()


class ExtensionUnavailableError(RuntimeError):
    def __init__(self, extension: str, cause: BaseException) -> None:
        super().__init__(f"the SQLite extension {extension!r} could not be loaded (this Python's sqlite3 must allow extensions): {cause}")
        self.extension = extension


_WRITER_PRAGMAS = ("PRAGMA journal_mode=WAL", "PRAGMA synchronous=NORMAL")


def connect(
    target: Path | str,
    *,
    extensions: Mapping[str, Callable[[sqlite3.Connection], object]] | None = None,
    timeout: float = 10.0,
) -> sqlite3.Connection:
    name = str(target)
    if name == ":memory:":
        conn = sqlite3.connect(name, check_same_thread=False, isolation_level=None, timeout=timeout)
    else:
        path = Path(target)
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=timeout)
    return _prepared(conn, extensions, _WRITER_PRAGMAS, timeout=timeout)


def connect_read_only(
    target: Path | str,
    *,
    extensions: Mapping[str, Callable[[sqlite3.Connection], object]] | None = None,
    timeout: float = 10.0,
) -> sqlite3.Connection:
    name = str(target)
    if name == ":memory:":
        conn = sqlite3.connect(name, check_same_thread=False, isolation_level=None, timeout=timeout)
    else:
        conn = sqlite3.connect(f"file:{Path(target)}?mode=ro", uri=True, check_same_thread=False, isolation_level=None, timeout=timeout)
    return _prepared(conn, extensions, ())


def _prepared(
    conn: sqlite3.Connection,
    extensions: Mapping[str, Callable[[sqlite3.Connection], object]] | None,
    pragmas: tuple[str, ...],
    *,
    timeout: float = 0,
) -> sqlite3.Connection:
    try:
        _load(conn, extensions or {})
        _configure(conn, pragmas, timeout=timeout)
    except BaseException:
        conn.close()
        raise
    return conn


def _configure(conn: sqlite3.Connection, pragmas: tuple[str, ...], *, timeout: float) -> None:
    deadline = monotonic() + timeout
    for pragma in pragmas:
        while True:
            try:
                conn.execute(pragma)
            except sqlite3.OperationalError as exc:
                remaining = deadline - monotonic()
                if not is_busy(exc) or remaining <= 0:
                    raise
                sleep(min(0.01, remaining))
            else:
                break


def _load(conn: sqlite3.Connection, extensions: Mapping[str, Callable[[sqlite3.Connection], object]]) -> None:
    for extension, loader in extensions.items():
        try:
            conn.enable_load_extension(True)  # noqa: FBT003
            loader(conn)
            conn.enable_load_extension(False)  # noqa: FBT003
        except (AttributeError, sqlite3.Error) as exc:
            raise ExtensionUnavailableError(extension, exc) from exc


@contextmanager
def transaction(conn: sqlite3.Connection, *, lock: threading.RLock | None = None) -> Generator[sqlite3.Connection]:
    if lock is not None:
        lock.acquire()
    try:
        if conn.in_transaction:
            name = f"sp_{next(_savepoints)}"
            conn.execute(f"SAVEPOINT {name}")
            try:
                yield conn
            except BaseException:
                conn.execute(f"ROLLBACK TO {name}")
                conn.execute(f"RELEASE {name}")
                raise
            conn.execute(f"RELEASE {name}")
            return
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    finally:
        if lock is not None:
            lock.release()


def to_text(value: datetime) -> str:
    if value.tzinfo is not None:
        value = value.astimezone(UTC).replace(tzinfo=None)
    return value.isoformat(sep=" ", timespec="microseconds")


def from_text(text: str) -> datetime:
    return datetime.strptime(text, _TEXT_FORMAT)  # noqa: DTZ007


def from_text_utc(text: str) -> datetime:
    return from_text(text).replace(tzinfo=UTC)


def is_corruption(exc: BaseException) -> bool:
    code = getattr(exc, "sqlite_errorcode", None) if isinstance(exc, sqlite3.DatabaseError) else None
    return code is not None and code & 0xFF in _DAMAGE_CODES


def is_busy(exc: BaseException) -> bool:
    code = getattr(exc, "sqlite_errorcode", None) if isinstance(exc, sqlite3.Error) else None
    return code is not None and code & 0xFF in _BUSY_CODES


def unreadable(path: Path) -> bool:
    if not path.exists():
        return False
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error:
        return False
    try:
        conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
    except sqlite3.DatabaseError as exc:
        return is_corruption(exc)
    finally:
        conn.close()
    return False


def integrity_ok(path: Path, *, extra: Callable[[sqlite3.Connection], object] | None = None, timeout: float = 5.0) -> bool:
    try:
        conn = sqlite3.connect(f"file:{path}?mode=rw", uri=True, isolation_level=None, timeout=timeout)
    except sqlite3.Error as exc:
        return _damaged(exc)
    try:
        if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            return False
        if extra is not None:
            extra(conn)
    except sqlite3.Error as exc:
        return _damaged(exc)
    finally:
        conn.close()
    return True


def _damaged(exc: sqlite3.Error) -> bool:
    if is_corruption(exc) or getattr(exc, "sqlite_errorcode", None) is None:
        return False
    raise exc


def move_aside(path: Path, destination: Callable[[Path], Path]) -> list[Path]:
    moved: list[Path] = []
    for src in (*(path.with_name(path.name + sfx) for sfx in _COMPANIONS), path):
        dst = destination(src)
        try:
            src.replace(dst)
        except FileNotFoundError:
            continue
        moved.append(dst)
    return moved


def set_aside(path: Path, *, at: datetime | None = None) -> list[Path]:
    stamp = (at or datetime.now(UTC)).astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    moved = move_aside(path, lambda src: src.with_name(f"{src.name}.corrupt-{stamp}"))
    _mark(path).unlink(missing_ok=True)
    return moved


MARK_SUFFIX = ".rebuild"


def _mark(path: Path) -> Path:
    return path.with_name(path.name + MARK_SUFFIX)


def mark_for_rebuild(path: Path | None, *, reason: str = "damaged") -> None:
    if path is not None:
        _mark(path).write_text(f"{reason}: rebuild before opening\n", encoding="utf-8")


def needs_rebuild(path: Path) -> bool:
    return _mark(path).exists()


def prepare(path: Path) -> list[Path]:
    if needs_rebuild(path) or unreadable(path):
        return set_aside(path)
    return []


def _statements(script: str) -> list[str]:
    out: list[str] = []
    pending = ""
    for line in script.splitlines(keepends=True):
        pending += line
        if sqlite3.complete_statement(pending):
            out.append(pending.strip())
            pending = ""
    return out


def ensure_schema(conn: sqlite3.Connection, *, version: int, script: str) -> bool:
    tables = sorted(
        cast("str", name) for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")
    )
    if "schema_meta" in tables:
        row = cast("tuple[int] | None", conn.execute("SELECT schema_version FROM schema_meta").fetchone())
        if row is not None and row[0] == version:
            return False
    with transaction(conn):
        for table in tables:
            conn.execute(f'DROP TABLE "{table}"')
        conn.execute("CREATE TABLE IF NOT EXISTS schema_meta (schema_version INTEGER PRIMARY KEY)")
        for statement in _statements(script):
            conn.execute(statement)
        conn.execute("INSERT INTO schema_meta (schema_version) VALUES (?)", [version])
    return True


__all__ = [
    "MARK_SUFFIX",
    "ExtensionUnavailableError",
    "connect",
    "connect_read_only",
    "ensure_schema",
    "from_text",
    "from_text_utc",
    "integrity_ok",
    "is_busy",
    "is_corruption",
    "mark_for_rebuild",
    "move_aside",
    "needs_rebuild",
    "prepare",
    "set_aside",
    "to_text",
    "transaction",
    "unreadable",
]
