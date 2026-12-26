from __future__ import annotations

import http.client

from any_proc.supervise import Health

from any_dev.spec import LOOPBACK

POLL = 0.1
TIMEOUT = 1.0


def probe_ready(port: int, path: str, *, timeout: float = TIMEOUT) -> Health:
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
    return int(url.rsplit(":", 1)[1].rstrip("/"))
