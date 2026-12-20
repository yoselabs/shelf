"""Start a child that inherits a held listening socket, so a restart of the child never frees the port."""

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
    """Start ``argv`` with ``sock`` inherited at its own descriptor number; ``{fd}`` in argv becomes that number.

    Only ``sock`` is inherited: every other descriptor above 2 is closed, and ``sock`` stays non-inheritable in this process.
    An ``argv`` with no ``{fd}`` is refused: the child could not know which descriptor is the listener. The child is a session
    leader (``stream_proc.spawn_leader``), so ``stream_proc.stop_tree`` stops its whole tree. A wrapper between this process and
    the server (``uv run`` keeps the descriptor; ``pnpm exec`` drops it, see the README) is the caller's to prove.
    """
    if not any(FD in part for part in argv):
        msg = f"argv names no {FD}: the child cannot tell which descriptor is the listener"
        raise ValueError(msg)
    fd = sock.fileno()
    return spawn_leader([part.replace(FD, str(fd)) for part in argv], cwd=cwd, env=env, pass_fds=(fd,), stdout=stdout, stderr=stderr)
