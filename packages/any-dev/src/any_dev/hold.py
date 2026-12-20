"""Bind a listening socket on 127.0.0.1 and keep it: the kernel, not a number, is what stops another process taking the port."""

from __future__ import annotations

import errno
import socket

from async_scope.asgi import LOOPBACK, ServeError, bind_loopback

from any_dev.errors import DevError

WALK = 64  # numbers tried from the preferred one; a bounded walk, never a loop that waits for a port to free
_LAST = 65535
_PROBE_TIMEOUT = 0.5


class NoPortError(DevError, RuntimeError):
    """No number in the walk could be bound."""


def hold(preferred: int, *, walk: int = WALK) -> socket.socket:
    """A listening socket on ``127.0.0.1``, bound to ``preferred`` or the first free number after it, within ``walk`` numbers.

    The caller keeps it open for the session's whole life and closes it to release the port. It stays non-inheritable
    (the interpreter's default) until :func:`any_dev.spawn_with_socket` hands it to one child.

    A number is skipped when a connection to it succeeds (some process listens there, a wildcard ``0.0.0.0``
    listener included, which the kernel would let this bind sit beside) or when the bind says ``EADDRINUSE``. Read the
    chosen number from ``sock.getsockname()[1]``. Every url built from it must spell ``127.0.0.1``: the hold is per
    address, so ``localhost`` (``::1`` first on macOS) can reach another process.
    """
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
    """True when something accepts on 127.0.0.1:port, or the probe cannot tell (anything but a refusal)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(_PROBE_TIMEOUT)
        return probe.connect_ex((LOOPBACK, port)) != errno.ECONNREFUSED
