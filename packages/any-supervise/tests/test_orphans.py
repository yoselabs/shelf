"""The reaper against real short-lived processes: only a worker whose launcher is gone, and only as recorded."""

from __future__ import annotations

import subprocess
import sys
from typing import TYPE_CHECKING

import pytest
from stream_proc import alive, proc_start

from any_supervise import Identity, Pair, Verdict, reap_orphans

if TYPE_CHECKING:
    from collections.abc import Iterator


def _start(code: str) -> subprocess.Popen[bytes]:
    return subprocess.Popen([sys.executable, "-c", code], start_new_session=True)


def _identity(p: subprocess.Popen[bytes]) -> Identity:
    start = proc_start(p.pid)
    assert start is not None
    return Identity(p.pid, start)


@pytest.fixture
def procs() -> Iterator[list[subprocess.Popen[bytes]]]:
    made: list[subprocess.Popen[bytes]] = []
    yield made
    for p in made:
        if p.poll() is None:
            p.kill()
        p.wait()


def _sleeper(made: list[subprocess.Popen[bytes]]) -> subprocess.Popen[bytes]:
    p = _start("import time; time.sleep(60)")
    made.append(p)
    return p


def test_a_worker_whose_launcher_is_gone_is_stopped(procs: list[subprocess.Popen[bytes]]) -> None:
    launcher, worker = _sleeper(procs), _sleeper(procs)
    pair = Pair("w", _identity(launcher), _identity(worker))
    launcher.kill()
    launcher.wait()
    (done,) = reap_orphans([pair], grace=2.0)
    assert done.verdict is Verdict.REAPED
    worker.wait(timeout=5)
    assert not alive(pair.worker.pid, pair.worker.start)


def test_a_worker_whose_launcher_lives_is_kept(procs: list[subprocess.Popen[bytes]]) -> None:
    launcher, worker = _sleeper(procs), _sleeper(procs)
    (done,) = reap_orphans([Pair("w", _identity(launcher), _identity(worker))], grace=2.0)
    assert done.verdict is Verdict.KEPT
    assert worker.poll() is None


def test_a_worker_that_already_ended_is_gone(procs: list[subprocess.Popen[bytes]]) -> None:
    launcher = _sleeper(procs)
    worker = _start("pass")
    procs.append(worker)
    pair = Pair("w", _identity(launcher), Identity(worker.pid, "0"))
    launcher.kill()
    launcher.wait()
    worker.wait()
    assert reap_orphans([pair])[0].verdict is Verdict.GONE


def test_a_recycled_worker_pid_is_never_signalled(procs: list[subprocess.Popen[bytes]]) -> None:
    launcher, bystander = _sleeper(procs), _sleeper(procs)
    stranger = Identity(bystander.pid, "a-start-token-it-never-had")
    pair = Pair("w", _identity(launcher), stranger)
    launcher.kill()
    launcher.wait()
    assert reap_orphans([pair])[0].verdict is Verdict.GONE
    assert bystander.poll() is None


def test_a_recycled_launcher_pid_counts_as_gone(procs: list[subprocess.Popen[bytes]]) -> None:
    other, worker = _sleeper(procs), _sleeper(procs)
    impostor = Identity(other.pid, "a-start-token-it-never-had")
    assert reap_orphans([Pair("w", impostor, _identity(worker))], grace=2.0)[0].verdict is Verdict.REAPED
