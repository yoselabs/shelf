from __future__ import annotations

import errno
import subprocess
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from stream_proc import proctable
from stream_proc.errors import StreamProcError
from stream_proc.hold import popen_held
from stream_proc.pump import MAX_LINE, Pump, check_max_line
from stream_proc.registered import popen_registered
from stream_proc.stall import Stall
from stream_proc.tree import stop_tree

if TYPE_CHECKING:
    import os
    import threading
    from collections.abc import Callable, Mapping, Sequence

    from stream_proc.owned import OwnedProcess

Kind = Literal["wall", "idle", "stall", "stopped", "rss"]
_FIRST_NAP_S = 0.001
_NAP_S = 0.02
_RSS_EVERY_S = 0.2


@dataclass(frozen=True, slots=True)
class Result:
    returncode: int | None
    signal: int | None
    timed_out: Kind | None
    pid: int
    pgid: int
    start: str | None
    secs: float
    survivors: tuple[int, ...] = ()
    exec_errno: int | None = None
    split_lines: int = 0


def _text(cb: Callable[[str], None] | None) -> Callable[[bytes], None] | None:
    # lossy-ok: input
    return None if cb is None else lambda raw: cb(raw.decode("utf-8", "replace"))


def _elapsed_limit(now: float, t0: float, last: float, timeout: float | None, idle: float | None) -> Kind | None:
    if timeout is not None and now >= t0 + timeout:
        return "wall"
    if idle is not None and now >= last + idle:
        return "idle"
    return None


def _wait(
    p: subprocess.Popen[bytes],
    *,
    t0: float,
    last: list[float],
    timeout: float | None,
    idle: float | None,
    stop: threading.Event | None,
    max_rss: int | None = None,
    stall: float | None = None,
) -> Kind | None:
    if p.poll() is not None:
        return None
    nap = _FIRST_NAP_S
    next_rss = time.monotonic() + _RSS_EVERY_S
    monitor = Stall(p.pid, t0) if stall is not None and stall > 0 and proctable.has_table() else None
    while True:
        now = time.monotonic()
        if monitor is not None and stall is not None and monitor.sampled(now=now, last_output=last[0], seconds=stall):
            return "stall"
        if max_rss is not None and now >= next_rss:
            next_rss = now + _RSS_EVERY_S
            if proctable.tree_rss(p.pid) > max_rss:
                return "rss"
        if (elapsed := _elapsed_limit(now, t0, last[0], timeout, idle)) is not None:
            return elapsed
        if stop is not None and stop.is_set():
            return "stopped"
        wait = nap
        if timeout is not None:
            wait = min(wait, t0 + timeout - now)
        if idle is not None:
            wait = min(wait, last[0] + idle - now)
        try:
            p.wait(max(0.0, wait))
        except subprocess.TimeoutExpired:
            nap = min(nap * 2, _NAP_S)
        else:
            return None


def run(
    argv: Sequence[str],
    *,
    cwd: str | os.PathLike[str] | None = None,
    env: Mapping[str, str] | None = None,
    on_stdout: Callable[[str], None] | None = None,
    on_stderr: Callable[[str], None] | None = None,
    timeout: float | None = None,
    idle: float | None = None,
    stall: float | None = None,
    stop: threading.Event | None = None,
    grace: float = 5.0,
    prove: float = 2.0,
    drain: float = 5.0,
    max_line: int = MAX_LINE,
    pass_fds: Sequence[int] = (),
    max_rss: int | None = None,
    on_stdout_chunk: Callable[[bytes], None] | None = None,
) -> Result:
    check_max_line(max_line)
    if max_rss is not None and not proctable.has_table():
        message = "max_rss needs a process table, and this host has none: the cap cannot be enforced"
        raise StreamProcError(message)
    t0 = time.monotonic()
    p, hold = popen_held(
        list(argv),
        cwd=cwd,
        env=None if env is None else dict(env),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
        pass_fds=tuple(pass_fds),
    )
    limits = _Limits(timeout, idle, stop, grace, prove, drain, max_line, max_rss, stall)
    streams = (_text(on_stdout), _text(on_stderr), on_stdout_chunk)
    return _supervise(p, streams, t0=t0, replay=hold.replay, limits=limits)


def run_registered(
    argv: Sequence[str],
    *,
    registered: Callable[[OwnedProcess], None],
    env: Mapping[str, str],
    cwd: str | os.PathLike[str] | None = None,
    timeout: float | None = None,
    on_line: Callable[[bytes], None] | None = None,
    stop: threading.Event | None = None,
    registration_timeout: float = 5.0,
    grace: float = 5.0,
    prove: float = 2.0,
    drain: float = 5.0,
    max_line: int = MAX_LINE,
) -> Result:
    check_max_line(max_line)
    t0 = time.monotonic()
    committed: list[OwnedProcess] = []

    def register(identity: OwnedProcess) -> None:
        registered(identity)
        committed.append(identity)

    try:
        p, _ = popen_registered(
            list(argv),
            registered=register,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
            registration_timeout=registration_timeout,
        )
    except OSError as error:
        if not committed:
            raise
        who = committed[0]
        return Result(None, None, None, who.pid, who.pgid, who.start, time.monotonic() - t0, exec_errno=error.errno or errno.EIO)
    limits = _Limits(timeout, None, stop, grace, prove, drain, max_line)
    return _supervise(p, (on_line, None, None), t0=t0, replay=lambda: None, limits=limits)


@dataclass(frozen=True, slots=True)
class _Limits:
    timeout: float | None
    idle: float | None
    stop: threading.Event | None
    grace: float
    prove: float
    drain: float
    max_line: int = MAX_LINE
    max_rss: int | None = None
    stall: float | None = None


def _supervise(
    p: subprocess.Popen[bytes],
    streams: tuple[Callable[[bytes], None] | None, ...],
    *,
    t0: float,
    replay: Callable[[], None],
    limits: _Limits,
) -> Result:
    last = [t0]
    pump = Pump(
        p,
        on_stdout=streams[0],
        on_stderr=streams[1],
        on_stdout_chunk=streams[2],
        touch=lambda: last.__setitem__(0, time.monotonic()),
        max_line=limits.max_line,
    )
    kind: Kind | None = None
    survivors: tuple[int, ...] = ()
    try:
        try:
            replay()
            pump.start()
            start = proctable.proc_start(p.pid)
            kind = _wait(
                p,
                t0=t0,
                last=last,
                timeout=limits.timeout,
                idle=limits.idle,
                stop=limits.stop,
                max_rss=limits.max_rss,
                stall=limits.stall,
            )
            if kind is not None:
                survivors = stop_tree(p, grace=limits.grace, prove=limits.prove)
        except BaseException:
            stop_tree(p, grace=limits.grace, prove=limits.prove)
            raise
        pump.drain(limits.drain if kind is None else 2.0)
    finally:
        pump.release()
    code = p.returncode
    sig = -code if code is not None and code < 0 else None
    return Result(None if sig else code, sig, kind, p.pid, p.pid, start, time.monotonic() - t0, survivors, split_lines=pump.splits)
