"""Start a child as the leader of a session of its own, and hand back the ``Popen`` that :func:`stream_proc.stop_tree` stops."""

from __future__ import annotations

import subprocess
from typing import IO, TYPE_CHECKING

from stream_proc.hold import MeasuredPopen, popen_held
from stream_proc.tree import stop_tree

if TYPE_CHECKING:
    import os
    from collections.abc import Mapping, Sequence


def spawn_leader(
    argv: Sequence[str],
    *,
    cwd: str | os.PathLike[str] | None = None,
    env: Mapping[str, str] | None = None,
    pass_fds: Sequence[int] = (),
    stdout: IO[bytes] | int = subprocess.DEVNULL,
    stderr: IO[bytes] | int = subprocess.STDOUT,
) -> MeasuredPopen:
    """``argv`` as a session leader, stdin ``/dev/null``, returned at once; its whole tree is :func:`stop_tree`'s to stop.

    ``pass_fds`` are the only descriptors above 2 the child inherits, at the numbers they have here (they stay non-inheritable
    in this process). ``stdout`` and ``stderr`` are what ``Popen`` takes; a ``PIPE`` is the caller's to read. ``env`` is used as
    given (None inherits). A SIGTERM or SIGINT landing during the spawn stops the child it started and then runs its handler.
    A spawn failure (``FileNotFoundError``, ``PermissionError``) raises natively.
    """
    child, hold = popen_held(
        list(argv),
        cwd=cwd,
        env=None if env is None else dict(env),
        stdin=subprocess.DEVNULL,
        stdout=stdout,
        stderr=stderr,
        start_new_session=True,
        pass_fds=tuple(pass_fds),
    )
    try:
        hold.replay()
    except BaseException:
        stop_tree(child)
        raise
    return child
