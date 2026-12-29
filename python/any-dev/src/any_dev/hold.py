from __future__ import annotations

import errno
import socket

from async_scope.asgi import LOOPBACK, ServeError, bind_loopback

from any_dev.errors import DevError

WALK = 64
_LAST = 65535
_PROBE_TIMEOUT = 0.5


class NoPortError(DevError, RuntimeError):
    pass


def hold(preferred: int, *, walk: int = WALK) -> socket.socket:
    if not 1 <= preferred <= _LAST or walk < 1:
        msg = f"preferred must be a port number and walk at least 1, not {preferred} and {walk}"
        raise ValueError(msg)
    last = min(preferred + walk - 1, _LAST)
    for number in range(preferred, last + 1):
        if _listening(number):
            continue
        try:
            return bind_loopback(LOOPBACK, number)
        except ServeError as exc:
            if getattr(exc.__cause__, "errno", None) != errno.EADDRINUSE:
                raise
    msg = f"no port from {preferred} to {last} could be bound on {LOOPBACK}"
    raise NoPortError(msg)


def _listening(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(_PROBE_TIMEOUT)
        return probe.connect_ex((LOOPBACK, port)) != errno.ECONNREFUSED
