"""Backup, restore and drill of a real SQLite file in a temp directory."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest

import sqlite_backup

if TYPE_CHECKING:
    from pathlib import Path

DAY = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)


def _make(path: Path, rows: int = 400) -> Path:
    conn = sqlite3.connect(path, isolation_level=None)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
    conn.executemany("INSERT INTO t (v) VALUES (?)", [("x" * 40,)] * rows)
    conn.close()
    return path


def _count(path: Path) -> int:
    conn = sqlite3.connect(path)
    try:
        return int(conn.execute("SELECT count(*) FROM t").fetchone()[0])
    finally:
        conn.close()


def _damage(path: Path) -> None:
    path.write_bytes(b"not a database" * 1000)
    for suffix in ("-wal", "-shm"):
        path.with_name(path.name + suffix).unlink(missing_ok=True)


def test_backup_writes_a_verified_copy_named_by_utc_day(tmp_path: Path) -> None:
    db = _make(tmp_path / "run.db")
    made = sqlite_backup.backup(db, tmp_path / "bak", clock=lambda: DAY)
    assert made is not None
    assert made.name == "run.db.20261216.bak"
    assert sqlite_backup.verify(made) == ""
    assert _count(made) == 400


def test_a_second_backup_the_same_utc_day_is_a_no_op(tmp_path: Path) -> None:
    db = _make(tmp_path / "run.db")
    first = sqlite_backup.backup(db, tmp_path / "bak", clock=lambda: DAY)
    again = sqlite_backup.backup(db, tmp_path / "bak", clock=lambda: DAY + timedelta(hours=5))
    assert first is not None
    assert again is None


def test_the_day_is_read_in_utc(tmp_path: Path) -> None:
    db = _make(tmp_path / "run.db")
    late = datetime(2026, 12, 16, 23, 30, tzinfo=UTC).astimezone(datetime.now().astimezone().tzinfo)
    made = sqlite_backup.backup(db, tmp_path / "bak", clock=lambda: late)
    assert made is not None
    assert made.name == "run.db.20261216.bak"


def test_only_the_newest_keep_are_kept(tmp_path: Path) -> None:
    db = _make(tmp_path / "run.db")
    for day in range(5):
        sqlite_backup.backup(db, tmp_path / "bak", keep=3, clock=lambda day=day: DAY + timedelta(days=day))
    names = sorted(p.name for p in (tmp_path / "bak").glob("*.bak"))
    assert names == ["run.db.20261218.bak", "run.db.20261219.bak", "run.db.20261220.bak"]


def test_retention_leaves_another_databases_backups_alone(tmp_path: Path) -> None:
    a, b = _make(tmp_path / "a.db"), _make(tmp_path / "b.db")
    for day in range(3):
        sqlite_backup.backup(a, tmp_path / "bak", keep=1, clock=lambda day=day: DAY + timedelta(days=day))
    sqlite_backup.backup(b, tmp_path / "bak", keep=1, clock=lambda: DAY)
    assert sorted(p.name for p in (tmp_path / "bak").glob("*.bak")) == ["a.db.20261218.bak", "b.db.20261216.bak"]


def test_a_copy_that_fails_its_check_replaces_nothing(tmp_path: Path) -> None:
    db = _make(tmp_path / "run.db", rows=1)
    good = sqlite_backup.backup(db, tmp_path / "bak", clock=lambda: DAY)
    assert good is not None
    before = good.read_bytes()
    with pytest.raises(sqlite_backup.BackupError, match="too small"):
        sqlite_backup.backup(db, tmp_path / "bak", clock=lambda: DAY + timedelta(days=1), min_bytes=10**9)
    assert good.read_bytes() == before
    assert sorted(p.name for p in (tmp_path / "bak").iterdir() if not p.name.startswith(".sqlite-backup")) == [good.name]


def test_backup_of_a_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        sqlite_backup.backup(tmp_path / "gone.db", tmp_path / "bak")


@pytest.mark.parametrize("content", [b"", b"short", b"not a database" * 1000])
def test_verify_names_why_a_file_is_not_sound(tmp_path: Path, content: bytes) -> None:
    bad = tmp_path / "bad.bak"
    bad.write_bytes(content)
    assert sqlite_backup.verify(bad) != ""
    assert sqlite_backup.verify(tmp_path / "absent.bak") != ""


def test_restore_sets_the_damaged_file_aside_and_brings_back_the_backup(tmp_path: Path) -> None:
    db = _make(tmp_path / "run.db")
    sqlite_backup.backup(db, tmp_path / "bak", clock=lambda: DAY)
    _damage(db)
    used = sqlite_backup.restore(db, tmp_path / "bak")
    assert used is not None
    assert _count(db) == 400
    assert [p.name for p in tmp_path.glob("run.db.corrupt-*")] != []
    conn = sqlite3.connect(db)
    assert conn.execute("PRAGMA journal_mode").fetchone() == ("wal",)
    conn.close()


def test_restore_skips_a_newer_backup_that_does_not_verify(tmp_path: Path) -> None:
    db = _make(tmp_path / "run.db")
    older = sqlite_backup.backup(db, tmp_path / "bak", clock=lambda: DAY)
    newer = sqlite_backup.backup(db, tmp_path / "bak", clock=lambda: DAY + timedelta(days=1))
    assert older is not None
    assert newer is not None
    newer.write_bytes(b"torn" * 2000)
    _damage(db)
    assert sqlite_backup.restore(db, tmp_path / "bak") == older
    assert _count(db) == 400


def test_restore_with_no_verifying_backup_leaves_the_file_untouched(tmp_path: Path) -> None:
    db = _make(tmp_path / "run.db")
    (tmp_path / "bak").mkdir()
    (tmp_path / "bak" / "run.db.20261216.bak").write_bytes(b"torn" * 2000)
    before = db.read_bytes()
    assert sqlite_backup.restore(db, tmp_path / "bak") is None
    assert db.read_bytes() == before
    assert list(tmp_path.glob("run.db.corrupt-*")) == []


def test_restore_when_the_file_is_missing_just_writes_it(tmp_path: Path) -> None:
    db = _make(tmp_path / "run.db")
    sqlite_backup.backup(db, tmp_path / "bak", clock=lambda: DAY)
    db.unlink()
    assert sqlite_backup.restore(db, tmp_path / "bak") is not None
    assert _count(db) == 400


def test_drill_passes_on_a_good_newest_and_fails_when_only_the_newest_is_bad(tmp_path: Path) -> None:
    db = _make(tmp_path / "run.db")
    sqlite_backup.backup(db, tmp_path / "bak", clock=lambda: DAY)
    newer = sqlite_backup.backup(db, tmp_path / "bak", clock=lambda: DAY + timedelta(days=1))
    assert sqlite_backup.drill(db, tmp_path / "bak") == ""
    assert newer is not None
    newer.write_bytes(b"torn" * 2000)
    assert "run.db.20261217.bak" in sqlite_backup.drill(db, tmp_path / "bak")


def test_drill_with_no_backup_says_so(tmp_path: Path) -> None:
    (tmp_path / "bak").mkdir()
    assert sqlite_backup.drill(tmp_path / "run.db", tmp_path / "bak") == "no backup"
