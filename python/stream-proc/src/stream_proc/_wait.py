from __future__ import annotations

import math
import select


def _poll(fd: int, flags: int, timeout: float) -> bool:
    poller = select.poll()
    poller.register(fd, flags)
    return bool(poller.poll(max(0, math.ceil(timeout * 1000))))


def readable(fd: int, timeout: float) -> bool:
    return _poll(fd, select.POLLIN, timeout)


def writable(fd: int, timeout: float) -> bool:
    return _poll(fd, select.POLLOUT, timeout)
