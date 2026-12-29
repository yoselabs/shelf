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

MIN_BYTES = 4096

_LOCK_NAME = ".sqlite-backup.lock"
_LOCK_WAIT = 60.0


class BackupError(Exception):
    pass


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _name(db: Path, day: str) -> str:
    return f"{db.name}.{day}.bak"


def _backups(db: Path, directory: Path) -> list[Path]:
    pattern = re.compile(re.escape(db.name) + r"\.\d{8}\.bak")
    return sorted((p for p in directory.glob("*.bak") if pattern.fullmatch(p.name)), key=lambda p: p.name, reverse=True)


def verify(path: Path, *, min_bytes: int = MIN_BYTES) -> str:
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
