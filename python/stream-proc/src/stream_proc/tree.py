from __future__ import annotations

import contextlib
import dataclasses
import os
import signal
import subprocess
import time
from typing import TYPE_CHECKING

from stream_proc import proctable

if TYPE_CHECKING:
    from collections.abc import Callable


@dataclasses.dataclass(frozen=True)
class StopReport:
    survivors: tuple[int, ...] = ()
    term_sent: bool = False
    term_delivered: bool = False
    kill_sent: bool = False
    kill_delivered: bool = False
    error: bool = False


class _Sent:
    def __init__(self) -> None:
        self.tried: set[int] = set()
        self.ok: set[int] = set()

    def call(self, sig: int, fn: Callable[[int, int], None], target: int) -> bool:
        self.tried.add(sig)
        try:
            fn(target, sig)
        except OSError:
            return False
        self.ok.add(sig)
        return True

    def report(self, survivors: tuple[int, ...], *, error: bool = False) -> StopReport:
        t, k = signal.SIGTERM, signal.SIGKILL
        return StopReport(survivors, t in self.tried, t in self.ok, k in self.tried, k in self.ok, error)


def own_ids() -> set[int]:
    ids = {os.getpid(), os.getpgrp(), os.getppid()}
    with contextlib.suppress(OSError):
        ids.add(os.getpgid(os.getppid()))
    return ids


def _hit_pid(pid: int, sig: int, sent: _Sent) -> None:
    if pid <= 1 or pid in own_ids():
        return
    sent.call(sig, os.kill, pid)


def _hit(pid: int, sig: int, sent: _Sent) -> None:
    if pid <= 1 or pid in own_ids():
        return
    with contextlib.suppress(OSError):
        pgid = os.getpgid(pid)
        if pgid > 1 and pgid not in own_ids():
            sent.call(sig, os.killpg, pgid)
    sent.call(sig, os.kill, pid)


def _leads(p: subprocess.Popen[bytes] | subprocess.Popen[str]) -> bool:
    try:
        return os.getpgid(p.pid) == p.pid
    except OSError:
        return p.returncode is not None and p.pid not in own_ids()


def _survivors(p: subprocess.Popen[bytes] | subprocess.Popen[str], *, led: bool, noted: dict[int, str]) -> list[int]:
    ours = own_ids()
    if not proctable.has_table():
        return [p.pid] if led and proctable.group_alive(p.pid) else []
    rows = proctable.table()
    live = {pid for pid, start in noted.items() if proctable.alive(pid, start)}
    if p.returncode is None and proctable.alive(p.pid):
        live.add(p.pid)
    if led:
        live |= {r.pid for r in rows.values() if r.pgid == p.pid and not r.state.startswith(("Z", "X"))}
    for pid in list(live):
        live |= {r.pid for r in proctable.descendants(pid, rows) if not r.state.startswith(("Z", "X"))}
    return sorted(live - ours)


def stop_tree(p: subprocess.Popen[bytes] | subprocess.Popen[str], *, grace: float = 5.0, prove: float = 2.0) -> tuple[int, ...]:
    return stop_tree_report(p, grace=grace, prove=prove).survivors


def stop_tree_report(p: subprocess.Popen[bytes] | subprocess.Popen[str], *, grace: float = 5.0, prove: float = 2.0) -> StopReport:
    sent = _Sent()
    try:
        survivors = _stop(p, grace, prove, sent)
    except Exception:  # noqa: BLE001
        return sent.report((), error=True)
    return sent.report(survivors)


def _stop(p: subprocess.Popen[bytes] | subprocess.Popen[str], grace: float, prove: float, sent: _Sent) -> tuple[int, ...]:
    led = _leads(p)
    rows = proctable.table()
    noted = {r.pid: r.start for r in proctable.descendants(p.pid, rows)}
    if led and p.pid not in own_ids():
        sent.call(signal.SIGTERM, os.kill, p.pid)
        sent.call(signal.SIGTERM, os.killpg, p.pid)
    elif p.returncode is None:
        _hit_pid(p.pid, signal.SIGTERM, sent)
    for pid in noted:
        _hit(pid, signal.SIGTERM, sent)
    end = time.monotonic() + grace
    while time.monotonic() < end:
        p.poll()
        if p.returncode is not None and not _survivors(p, led=led, noted=noted):
            return ()
        time.sleep(0.02)
    end = time.monotonic() + prove
    while True:
        if led and p.returncode is None and p.pid not in own_ids():
            sent.call(signal.SIGKILL, os.killpg, p.pid)
        left = _survivors(p, led=led, noted=noted)
        for pid in left:
            if pid != p.pid or led:
                _hit(pid, signal.SIGKILL, sent)
            else:
                _hit_pid(pid, signal.SIGKILL, sent)
        p.poll()
        left = _survivors(p, led=led, noted=noted)
        if (not left and p.returncode is not None) or time.monotonic() >= end:
            break
        time.sleep(0.02)
    with contextlib.suppress(subprocess.TimeoutExpired):
        p.wait(timeout=1)
    return tuple(_survivors(p, led=led, noted=noted))
