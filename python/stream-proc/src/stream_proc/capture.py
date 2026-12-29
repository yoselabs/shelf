from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass
from typing import IO, TYPE_CHECKING

from stream_proc.hold import popen_held
from stream_proc.pump import Pump
from stream_proc.runner import _wait
from stream_proc.tree import stop_tree

if TYPE_CHECKING:
    import os
    from collections.abc import Mapping, Sequence

TIMEOUT_EXIT = 124


@dataclass(frozen=True, slots=True)
class Captured:
    exit: int
    out: bytes
    err: bytes
    secs: float
    timed_out: bool
    survivors: tuple[int, ...] = ()
    peak_rss: int | None = None

    @property
    def text(self) -> str:
        # lossy-ok: display
        return self.out.decode("utf-8", "replace")

    @property
    def err_text(self) -> str:
        # lossy-ok: display
        return self.err.decode("utf-8", "replace")


def capture(
    argv: Sequence[str],
    *,
    cwd: str | os.PathLike[str] | None = None,
    env: Mapping[str, str] | None = None,
    timeout: float,
    input: bytes | None = None,  # noqa: A002
    stdin: int | IO[bytes] | IO[str] | None = subprocess.DEVNULL,
    grace: float = 5.0,
    drain: float = 2.0,
) -> Captured:
    return _run(argv, cwd=cwd, env=env, timeout=timeout, input=input, stdin=stdin, grace=grace, drain=drain, pipe=subprocess.PIPE)


def run_inherited(
    argv: Sequence[str],
    *,
    cwd: str | os.PathLike[str] | None = None,
    env: Mapping[str, str] | None = None,
    timeout: float,
    stdin: int | IO[bytes] | IO[str] | None = subprocess.DEVNULL,
    grace: float = 5.0,
) -> int:
    return _run(argv, cwd=cwd, env=env, timeout=timeout, input=None, stdin=stdin, grace=grace, drain=0.0, pipe=None).exit


def _run(
    argv: Sequence[str],
    *,
    cwd: str | os.PathLike[str] | None,
    env: Mapping[str, str] | None,
    timeout: float,
    input: bytes | None,  # noqa: A002
    stdin: int | IO[bytes] | IO[str] | None,
    grace: float,
    drain: float,
    pipe: int | None,
) -> Captured:
    if input is not None and stdin != subprocess.DEVNULL:
        msg = "give input or stdin, not both"
        raise ValueError(msg)
    t0 = time.monotonic()
    p, hold = popen_held(
        list(argv),
        cwd=cwd,
        env=None if env is None else dict(env),
        stdin=subprocess.PIPE if input is not None else stdin,
        stdout=pipe,
        stderr=pipe,
        start_new_session=True,
    )
    out: list[bytes] = []
    err: list[bytes] = []
    pump = Pump(p, on_stdout=out.append, on_stderr=err.append, stdin=input)
    survivors: tuple[int, ...] = ()
    timed = False
    try:
        try:
            hold.replay()
            pump.start()
            timed = _wait(p, t0=t0, last=[t0], timeout=timeout, idle=None, stop=None) is not None
            if timed:
                survivors = stop_tree(p, grace=grace)
        except BaseException:
            stop_tree(p, grace=grace)
            raise
        pump.drain(drain)
    finally:
        pump.release()
    code = p.returncode
    exit_ = TIMEOUT_EXIT if timed else (code if code is not None else -1)
    return Captured(exit_, b"".join(out), b"".join(err), time.monotonic() - t0, timed, survivors, p.peak_rss)
