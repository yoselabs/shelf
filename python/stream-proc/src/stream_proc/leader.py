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
