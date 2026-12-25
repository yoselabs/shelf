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
    digest = hashlib.sha256(str(root).encode("utf-8")).digest()
    return FLOOR + int.from_bytes(digest[:8], "big") % SPAN


def bind_walking(make: Callable[[int], _T], preferred: int) -> _T:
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
