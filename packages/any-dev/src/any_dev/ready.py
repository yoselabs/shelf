"""Readiness: one HTTP GET on 127.0.0.1, answered with an ``any_proc`` :class:`Health`."""

from __future__ import annotations

import http.client

from any_proc.supervise import Health

from any_dev.spec import LOOPBACK

POLL = 0.1  # seconds between the readiness GETs of a service that is starting
TIMEOUT = 1.0  # a held socket accepts in the kernel while the child is not serving: a GET then hangs, so the wait is short


def probe_ready(port: int, path: str, *, timeout: float = TIMEOUT) -> Health:
    """``up`` when ``GET path`` answers below 400; ``down`` with the reason otherwise (refused, no answer, an error status)."""
    connection = http.client.HTTPConnection(LOOPBACK, port, timeout=timeout)
    try:
        connection.request("GET", path)
        status = connection.getresponse().status
    except (OSError, http.client.HTTPException) as exc:
        return Health("down", reason=f"GET {path}: {type(exc).__name__}: {exc}")
    finally:
        connection.close()
    return Health("up") if status < 400 else Health("down", reason=f"GET {path}: HTTP {status}")


def port_of(url: str) -> int:
    """The port of a ``http://127.0.0.1:<port>/`` url this package built."""
    return int(url.rsplit(":", 1)[1].rstrip("/"))
