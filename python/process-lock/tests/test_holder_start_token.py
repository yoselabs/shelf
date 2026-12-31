from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path

import pytest
import stream_proc
from process_lock import Holder, LockHeldError, ProcessLock, holder, holder_alive, pid_namespace

NAMESPACE = Path("/proc/self/ns/pid")


def _held_elsewhere(path: Path, body: bytes) -> int:
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    os.write(fd, body)
    return fd


def test_a_written_record_keeps_its_keys_in_order_and_ends_with_the_start_token(tmp_path: Path) -> None:
    token = stream_proc.proc_start(os.getpid())
    if token is None:
        pytest.skip("no process table on this OS")
    with ProcessLock.acquire(tmp_path / "a.lock", label="x", meta={"n": 1}) as lock:
        record = json.loads(lock.path.read_text(encoding="utf-8"))
    assert list(record)[:5] == ["pid", "created", "label", "meta", "start"]
    assert record["start"] == token
    assert (record["pid"], record["label"], record["meta"]) == (os.getpid(), "x", {"n": 1})


def test_an_old_record_without_a_start_token_still_parses(tmp_path: Path) -> None:
    path = tmp_path / "old.lock"
    path.write_text(json.dumps({"pid": 7, "created": 1.5, "label": "old", "meta": {}}), encoding="utf-8")
    parsed = holder(path)
    assert parsed is not None
    assert (parsed.pid, parsed.created, parsed.label, parsed.start) == (7, 1.5, "old", None)
    path.write_text("42", encoding="utf-8")
    bare = holder(path)
    assert bare is not None
    assert (bare.pid, bare.start) == (42, None)


def test_a_live_pid_with_another_start_token_is_a_gone_holder(tmp_path: Path) -> None:
    if stream_proc.proc_start(os.getpid()) is None:
        pytest.skip("no process table on this OS")
    path = tmp_path / "reused.lock"
    fd = _held_elsewhere(path, json.dumps({"pid": os.getpid(), "created": 1.0, "start": "not-our-start"}).encode())
    try:
        with pytest.raises(LockHeldError) as caught:
            ProcessLock.acquire(path)
        assert str(caught.value).endswith(f"held by an inherited descriptor; recorded holder pid {os.getpid()} is gone")
    finally:
        os.close(fd)


def test_a_live_pid_with_its_own_start_token_is_a_live_holder(tmp_path: Path) -> None:
    token = stream_proc.proc_start(os.getpid())
    if token is None:
        pytest.skip("no process table on this OS")
    path = tmp_path / "live.lock"
    fd = _held_elsewhere(path, json.dumps({"pid": os.getpid(), "created": 1.0, "start": token}).encode())
    try:
        with pytest.raises(LockHeldError) as caught:
            ProcessLock.acquire(path)
        assert str(caught.value) == f"{path.resolve()} is locked by another process (pid {os.getpid()})"
    finally:
        os.close(fd)


def _record(fields: dict[str, object]) -> bytes:
    return json.dumps(fields).encode()


def test_a_record_names_the_pid_namespace_its_pid_belongs_to(tmp_path: Path) -> None:
    with ProcessLock.acquire(tmp_path / "a.lock") as lock:
        seen = holder(lock.path)
    assert seen is not None
    assert seen.ns == pid_namespace()


def test_a_holder_from_another_pid_namespace_is_never_judged_gone_by_its_pid() -> None:
    foreign = Holder(pid=2**22 - 3, created=1.0, start="not-ours", ns="pid:[4026539999]")
    assert holder_alive(foreign)


def test_a_holder_from_this_namespace_is_judged_by_its_pid_and_start() -> None:
    mine = pid_namespace()
    assert not holder_alive(Holder(pid=2**22 - 3, created=1.0, start="x", ns=mine))
    assert not holder_alive(Holder(pid=2**22 - 3, created=1.0))


def test_a_lock_held_from_another_pid_namespace_is_not_broken_as_stale(tmp_path: Path) -> None:
    path = tmp_path / "gate.lock"
    fd = _held_elsewhere(path, _record({"pid": 2**22 - 3, "created": 1.0, "start": "not-ours", "ns": "pid:[4026539999]"}))
    try:
        with pytest.raises(LockHeldError) as caught:
            ProcessLock.acquire(path, break_stale=True)
        assert "gone" not in str(caught.value)
        assert path.exists()
    finally:
        os.close(fd)


def test_a_lock_held_by_a_dead_pid_of_this_namespace_is_still_broken(tmp_path: Path) -> None:
    path = tmp_path / "gate.lock"
    fd = _held_elsewhere(path, _record({"pid": 2**22 - 3, "created": 1.0, "start": "x", "ns": pid_namespace()}))
    try:
        with ProcessLock.acquire(path, break_stale=True) as lock:
            assert lock.path == path.resolve()
    finally:
        os.close(fd)


def test_pid_namespace_names_this_process_namespace() -> None:
    assert pid_namespace() == (str(NAMESPACE.readlink()) if NAMESPACE.exists() else None)
