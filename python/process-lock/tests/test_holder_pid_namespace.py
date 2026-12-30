from __future__ import annotations

import fcntl
import json
import os
from typing import TYPE_CHECKING

import pytest
from process_lock import Holder, LockHeldError, ProcessLock, holder, holder_alive, pid_namespace

if TYPE_CHECKING:
    from pathlib import Path

NAMESPACE = "/proc/self/ns/pid"
pytestmark = pytest.mark.skipif(not os.path.exists(NAMESPACE), reason="no pid namespaces on this OS")


def _held_elsewhere(path: Path, record: dict[str, object]) -> int:
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    os.write(fd, json.dumps(record).encode())
    return fd


def test_a_record_names_the_pid_namespace_its_pid_belongs_to(tmp_path: Path) -> None:
    with ProcessLock.acquire(tmp_path / "a.lock") as lock:
        seen = holder(lock.path)
    assert seen is not None
    assert seen.ns == os.readlink(NAMESPACE)


def test_a_holder_from_another_pid_namespace_is_never_judged_gone_by_its_pid() -> None:
    # pid 2 inside a sandbox is some unrelated process (or none) out here; its start token cannot match either.
    foreign = Holder(pid=2**22 - 3, created=1.0, start="not-ours", ns="pid:[4026539999]")
    assert holder_alive(foreign)


def test_a_holder_from_this_namespace_is_judged_by_its_pid_and_start() -> None:
    mine = os.readlink(NAMESPACE)
    assert not holder_alive(Holder(pid=2**22 - 3, created=1.0, start="x", ns=mine))
    assert not holder_alive(Holder(pid=2**22 - 3, created=1.0))


def test_a_lock_held_from_another_pid_namespace_is_not_broken_as_stale(tmp_path: Path) -> None:
    path = tmp_path / "gate.lock"
    fd = _held_elsewhere(path, {"pid": 2**22 - 3, "created": 1.0, "start": "not-ours", "ns": "pid:[4026539999]"})
    try:
        with pytest.raises(LockHeldError) as caught:
            ProcessLock.acquire(path, break_stale=True)
        assert "gone" not in str(caught.value)
        assert path.exists()
    finally:
        os.close(fd)


def test_a_lock_held_by_a_dead_pid_of_this_namespace_is_still_broken(tmp_path: Path) -> None:
    path = tmp_path / "gate.lock"
    fd = _held_elsewhere(path, {"pid": 2**22 - 3, "created": 1.0, "start": "x", "ns": os.readlink(NAMESPACE)})
    try:
        with ProcessLock.acquire(path, break_stale=True) as lock:
            assert lock.path == path.resolve()
    finally:
        os.close(fd)


def test_pid_namespace_names_this_process_namespace() -> None:
    assert pid_namespace() == os.readlink(NAMESPACE)
