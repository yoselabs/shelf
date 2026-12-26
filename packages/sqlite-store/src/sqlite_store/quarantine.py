from __future__ import annotations

import fcntl
import sqlite3
import time
from pathlib import Path

from sqlite_sidecar import move_aside


def quarantine(path: Path) -> Path:
    bad = path.with_name(f"{path.name}.bad-{time.time_ns()}")
    move_aside(path, lambda src: bad.with_name(bad.name + src.name[len(path.name) :]))
    return bad


def quarantine_if_needed(path: Path, versions: frozenset[int]) -> None:
    lock_path = Path(str(path) + ".schema.lock")
    with lock_path.open("a+b") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            probe = sqlite3.connect(path, isolation_level=None, timeout=5.0)
            try:
                version = int(probe.execute("PRAGMA user_version").fetchone()[0])
            finally:
                probe.close()
            if version in versions:
                quarantine(path)
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
