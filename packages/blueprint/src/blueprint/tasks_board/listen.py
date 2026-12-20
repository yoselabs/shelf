"""Where the tasks board listens: a preferred port stable per worktree, then the next free one.

The caller binds the real listener on each candidate and keeps the one that held, so no number is probed, closed and handed on
(that race belongs to bind-close-return). The range sits below the ephemeral range of macOS and Linux, so port-0 binds
elsewhere never land in it.
"""

from __future__ import annotations

import errno
import hashlib
from typing import TYPE_CHECKING, TypeVar

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

_T = TypeVar("_T")
FLOOR = 21000
SPAN = 8000


def preferred_port(root: Path) -> int:
    """The port this worktree asks for first: the same for the same path, so a reopened tab finds the board."""
    digest = hashlib.sha256(str(root).encode("utf-8")).digest()
    return FLOOR + int.from_bytes(digest[:8], "big") % SPAN


def bind_walking(make: Callable[[int], _T], preferred: int) -> _T:
    """`make(port)` for the preferred port, then each next one (wrapping inside the range) until one is not in use."""
    start = (preferred - FLOOR) % SPAN
    for step in range(SPAN):
        port = FLOOR + (start + step) % SPAN
        try:
            return make(port)
        except OSError as err:
            if err.errno != errno.EADDRINUSE:
                raise
    msg = f"no free port in {FLOOR}-{FLOOR + SPAN - 1}"
    raise OSError(errno.EADDRINUSE, msg)
