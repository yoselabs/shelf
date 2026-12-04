from __future__ import annotations

import os
import threading
from typing import TYPE_CHECKING

import pytest
from atomic_io import (
    TooLargeError,
    WriteOnceConflictError,
    fsync_directory,
    read_capped,
    write_new_bytes,
    write_new_text,
    write_once_bytes,
)

if TYPE_CHECKING:
    from pathlib import Path


def test_write_new_creates_with_parents_and_leaves_no_temp(tmp_path: Path) -> None:
    target = tmp_path / "a" / "b.txt"
    write_new_text(target, "hi")
    assert target.read_text(encoding="utf-8") == "hi"
    assert [p.name for p in target.parent.iterdir()] == ["b.txt"]


def test_write_new_refuses_to_overwrite(tmp_path: Path) -> None:
    target = tmp_path / "f"
    write_new_bytes(target, b"one")
    with pytest.raises(FileExistsError):
        write_new_bytes(target, b"two")
    assert target.read_bytes() == b"one"
    assert [p.name for p in tmp_path.iterdir()] == ["f"]


def test_write_new_mode_is_process_default(tmp_path: Path) -> None:
    old = os.umask(0o022)
    try:
        write_new_bytes(tmp_path / "f", b"x")
    finally:
        os.umask(old)
    assert (tmp_path / "f").stat().st_mode & 0o777 == 0o644


def test_write_new_crash_before_link_leaves_no_target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_args: object, **_kw: object) -> None:
        message = "link failed"
        raise OSError(message)

    monkeypatch.setattr(os, "link", boom)
    with pytest.raises(OSError, match="link failed"):
        write_new_bytes(tmp_path / "f", b"x")
    assert list(tmp_path.iterdir()) == []


def test_write_new_race_has_one_winner(tmp_path: Path) -> None:
    target = tmp_path / "f"
    wins: list[int] = []

    def go(n: int) -> None:
        try:
            write_new_bytes(target, str(n).encode())
            wins.append(n)
        except FileExistsError:
            pass

    threads = [threading.Thread(target=go, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(wins) == 1
    assert target.read_bytes() == str(wins[0]).encode()


def test_write_once_replay_and_conflict(tmp_path: Path) -> None:
    target = tmp_path / "seal"
    assert write_once_bytes(target, b"v1") is True
    assert write_once_bytes(target, b"v1") is False
    with pytest.raises(WriteOnceConflictError):
        write_once_bytes(target, b"v2")
    with pytest.raises(FileExistsError):
        write_once_bytes(target, b"v1 but longer")
    assert target.read_bytes() == b"v1"


def test_read_capped(tmp_path: Path) -> None:
    f = tmp_path / "f"
    f.write_bytes(b"x" * 10)
    assert read_capped(f, 10) == b"x" * 10
    with pytest.raises(TooLargeError):
        read_capped(f, 9)
    with pytest.raises(FileNotFoundError):
        read_capped(tmp_path / "missing", 10)


def test_write_new_fsyncs_file_and_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    synced: list[int] = []
    real = os.fsync
    monkeypatch.setattr(os, "fsync", lambda fd: (synced.append(fd), real(fd))[1])
    write_new_bytes(tmp_path / "f", b"x")
    assert len(synced) == 2
    fsync_directory(tmp_path)
    assert len(synced) == 3
