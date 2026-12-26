from __future__ import annotations

import subprocess
from typing import IO, TYPE_CHECKING

from stream_proc import MeasuredPopen, spawn_leader

if TYPE_CHECKING:
    import os
    import socket
    from collections.abc import Mapping, Sequence

FD = "{fd}"


def spawn_with_socket(
    argv: Sequence[str],
    sock: socket.socket,
    *,
    cwd: str | os.PathLike[str] | None = None,
    env: Mapping[str, str] | None = None,
    stdout: IO[bytes] | int = subprocess.DEVNULL,
    stderr: IO[bytes] | int = subprocess.STDOUT,
) -> MeasuredPopen:
    if not any(FD in part for part in argv):
        msg = f"argv names no {FD}: the child cannot tell which descriptor is the listener"
        raise ValueError(msg)
    fd = sock.fileno()
    return spawn_leader([part.replace(FD, str(fd)) for part in argv], cwd=cwd, env=env, pass_fds=(fd,), stdout=stdout, stderr=stderr)
