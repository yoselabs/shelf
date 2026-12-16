"""A verified backup of a SQLite file, and restore of the newest backup that verifies."""

from __future__ import annotations

import re
import shutil
import sqlite3
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import atomic_io
import process_lock
import sqlite_sidecar

if TYPE_CHECKING:
    from collections.abc import Callable

#: Smaller than any database holding a table: a shorter file is a failed copy.
MIN_BYTES = 4096

_LOCK_NAME = ".sqlite-backup.lock"
_LOCK_WAIT = 60.0


class BackupError(Exception):
    """A backup was made and failed its check; nothing was replaced."""


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _name(db: Path, day: str) -> str:
    return f"{db.name}.{day}.bak"


def _backups(db: Path, directory: Path) -> list[Path]:
    """This database's backups, newest first (the day is in the name)."""
    pattern = re.compile(re.escape(db.name) + r"\.\d{8}\.bak")
    return sorted((p for p in directory.glob("*.bak") if pattern.fullmatch(p.name)), key=lambda p: p.name, reverse=True)


def verify(path: Path, *, min_bytes: int = MIN_BYTES) -> str:
    """Why ``path`` is not a sound database, or ``""`` when it is.

    A size floor, then ``PRAGMA quick_check`` on a fresh read-only connection.
    """
    try:
        size = path.stat().st_size
    except OSError as exc:
        return f"unreadable: {exc}"
    if size < min_bytes:
        return f"too small: {size} bytes, floor {min_bytes}"
    try:
        conn = sqlite_sidecar.connect_read_only(path)
    except sqlite3.Error as exc:
        return f"cannot open: {exc}"
    try:
        rows = conn.execute("PRAGMA quick_check").fetchall()
    except sqlite3.DatabaseError as exc:
        if sqlite_sidecar.is_corruption(exc):
            return f"damaged: {exc}"
        raise
    finally:
        conn.close()
    return "" if rows == [("ok",)] else f"quick_check: {rows[0][0]}"


def backup(
    db: Path,
    directory: Path,
    *,
    keep: int = 7,
    clock: Callable[[], datetime] = _utc_now,
    min_bytes: int = MIN_BYTES,
) -> Path | None:
    """Write today's verified copy of ``db`` into ``directory``; return its path.

    ``None`` when today's backup (UTC, by file name) already exists: a second call that day is a no-op.
    The copy is ``VACUUM INTO`` a temp file beside its target and only a copy that verifies is swapped
    in (:class:`BackupError` otherwise, the temp file removed, nothing replaced). The ``keep`` newest
    backups of this file are kept. Raises ``FileNotFoundError`` when ``db`` does not exist.
    """
    if keep < 1:
        message = "keep must be at least 1"
        raise ValueError(message)
    if not db.is_file():
        raise FileNotFoundError(db)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / _name(db, clock().astimezone(UTC).strftime("%Y%m%d"))
    with process_lock.ProcessLock.acquire(directory / _LOCK_NAME, timeout=_LOCK_WAIT):
        if target.exists():
            return None
        with tempfile.TemporaryDirectory(dir=directory, prefix=".tmp-") as scratch:
            copy = Path(scratch) / "copy.db"
            source = sqlite_sidecar.connect_read_only(db)
            try:
                source.execute("VACUUM INTO ?", (str(copy),))
            finally:
                source.close()

            def check(_staged: Path) -> None:
                if reason := verify(copy, min_bytes=min_bytes):
                    message = f"backup of {db.name} failed its check: {reason}"
                    raise BackupError(message)

            with copy.open("rb") as stream:
                atomic_io.atomic_write_stream(target, stream, before_swap=check)
        for old in _backups(db, directory)[keep:]:
            old.unlink(missing_ok=True)
    return target


def restore(db: Path, directory: Path, *, min_bytes: int = MIN_BYTES) -> Path | None:
    """Put the newest backup that verifies in place of ``db``; return the backup used.

    ``None`` when no backup verifies: ``db`` is then left as it is. Otherwise a present ``db`` is first set aside
    with its ``-wal`` and ``-shm`` (:func:`sqlite_sidecar.set_aside`), the backup is copied beside it and swapped in,
    and the file is opened once so it is back in WAL mode. Nothing may have ``db`` open meanwhile.
    """
    with process_lock.ProcessLock.acquire(directory / _LOCK_NAME, timeout=_LOCK_WAIT):
        chosen = next((b for b in _backups(db, directory) if not verify(b, min_bytes=min_bytes)), None)
        if chosen is None:
            return None
        if db.exists():
            sqlite_sidecar.set_aside(db)
        else:
            for companion in (db.with_name(db.name + "-wal"), db.with_name(db.name + "-shm")):
                companion.unlink(missing_ok=True)
        db.parent.mkdir(parents=True, exist_ok=True)
        with chosen.open("rb") as stream:
            atomic_io.atomic_write_stream(db, stream)
        sqlite_sidecar.connect(db).close()
    return chosen


def drill(db: Path, directory: Path, *, min_bytes: int = MIN_BYTES) -> str:
    """Prove the newest backup restores: copy it to a temp file and check it; ``""`` when it does, else why not.

    Only the newest is judged: a drill that fell back to an older backup would hide that the latest is bad.
    """
    with process_lock.ProcessLock.acquire(directory / _LOCK_NAME, timeout=_LOCK_WAIT):
        found = _backups(db, directory)
        if not found:
            return "no backup"
        with tempfile.TemporaryDirectory(dir=directory) as scratch:
            copy = Path(scratch) / "drill.db"
            shutil.copyfile(found[0], copy)
            if reason := verify(copy, min_bytes=min_bytes):
                return f"{found[0].name}: {reason}"
            if not sqlite_sidecar.integrity_ok(copy):
                return f"{found[0].name}: integrity_check failed"
    return ""


__all__ = ["MIN_BYTES", "BackupError", "backup", "drill", "restore", "verify"]
