"""probe: is a path locked now, and by whom, without taking the lock."""

from __future__ import annotations

import os
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest
from process_lock import Probe, ProcessLock, held, probe

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

_HOLDER = (
    "import sys\nfrom pathlib import Path\nfrom process_lock import ProcessLock\n"
    "ProcessLock.acquire(Path(sys.argv[1]), label='other', meta={'n': 1})\nprint('READY', flush=True)\nsys.stdin.readline()\n"
)


@pytest.fixture
def other(tmp_path: Path) -> Iterator[subprocess.Popen[str]]:
    proc = subprocess.Popen(
        [sys.executable, "-c", _HOLDER, str(tmp_path / "p.lock")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )
    assert proc.stdout is not None
    assert proc.stdout.readline().strip() == "READY"
    try:
        yield proc
    finally:
        assert proc.stdin is not None
        proc.stdin.close()
        proc.wait(timeout=10)
        proc.stdout.close()


def test_a_missing_file_is_free_and_stays_missing(tmp_path: Path) -> None:
    assert probe(tmp_path / "none.lock") == Probe(held=False)
    assert not (tmp_path / "none.lock").exists()


def test_another_process_holding_it_is_seen_with_its_record(tmp_path: Path, other: subprocess.Popen[str]) -> None:
    seen = probe(tmp_path / "p.lock")
    assert seen.held
    assert seen.holder is not None
    assert (seen.holder.pid, seen.holder.label, seen.holder.meta) == (other.pid, "other", {"n": 1})


def test_this_process_holding_it_is_seen_and_probing_keeps_nothing(tmp_path: Path) -> None:
    path = tmp_path / "p.lock"
    with ProcessLock.acquire_exclusive(path, label="me"):
        seen = probe(path)
        assert seen.held
        assert seen.holder is not None
        assert seen.holder.pid == os.getpid()
    assert probe(path).held is False
    assert held() == frozenset()


def test_a_released_lock_leaves_its_record_but_is_free(tmp_path: Path) -> None:
    path = tmp_path / "p.lock"
    ProcessLock.acquire(path, label="gone").release()
    assert probe(path) == Probe(held=False)  # the file keeps its last record; free means no flock, so no holder is reported


def test_probing_does_not_stop_a_later_acquire(tmp_path: Path) -> None:
    path = tmp_path / "p.lock"
    ProcessLock.acquire(path).release()
    probe(path)
    lock = ProcessLock.acquire_exclusive(path)
    lock.release()


def test_an_unreadable_lock_is_an_error_not_free(tmp_path: Path) -> None:
    path = tmp_path / "p.lock"
    path.write_text("")
    path.chmod(0)
    try:
        if os.access(path, os.R_OK):
            pytest.skip("permission bits are not enforced for this user")
        with pytest.raises(PermissionError):
            probe(path)
    finally:
        path.chmod(0o600)
