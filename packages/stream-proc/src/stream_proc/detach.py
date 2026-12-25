from __future__ import annotations

import dataclasses
import subprocess
from typing import TYPE_CHECKING

from stream_proc import proctable
from stream_proc.owned import IdentityUnavailableError
from stream_proc.tree import stop_tree

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path


@dataclasses.dataclass(frozen=True, slots=True)
class Detached:
    pid: int
    start: str


_CHILDREN: list[subprocess.Popen[bytes]] = []


def _reap_finished() -> None:
    _CHILDREN[:] = [c for c in _CHILDREN if c.poll() is None]


def spawn_detached(argv: Sequence[str], *, cwd: Path, env: Mapping[str, str], log: Path) -> Detached:
    _reap_finished()
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as out:
        p = subprocess.Popen(
            list(argv),
            cwd=cwd,
            env=dict(env),
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            close_fds=True,
        )
    start = proctable.proc_start(p.pid)
    if start is None:
        stop_tree(p)
        msg = f"cannot read the start identity of pid {p.pid} ({argv[0]}): no process table, or it exited at once"
        raise IdentityUnavailableError(msg)
    _CHILDREN.append(p)
    return Detached(p.pid, start)
