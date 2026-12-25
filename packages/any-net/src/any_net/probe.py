from __future__ import annotations

import contextlib
import json
import re
import socket
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import NotRequired, TypedDict, cast

from any_versioned import Versioned
from atomic_io import atomic_write_text

Resolve = Callable[[str, int], str]
Connect = Callable[[tuple[str, int], float], None]

NEUTRAL = ("one.one.one.one:443",)
IP_LITERAL = "1.1.1.1:443"
_IPV4 = re.compile(r"\d+\.\d+\.\d+\.\d+")
_STORED = Versioned(current=1, key="v")


@dataclass(frozen=True)
class Probe:
    up: bool
    ip_up: bool
    why: str
    per_host: dict[str, str]
    at: float
    ms: int = 0
    since: float | None = None


def _split(host: str) -> tuple[str, int]:
    host = host.strip()
    if host.count(":") == 1 and host.rsplit(":", 1)[1].isdigit():
        name, port = host.rsplit(":", 1)
        return name, int(port)
    return host, 443


def _resolve(name: str, port: int) -> str:
    return str(socket.getaddrinfo(name, port, type=socket.SOCK_STREAM)[0][4][0])


def _connect(addr: tuple[str, int], timeout: float) -> None:
    socket.create_connection(addr, timeout).close()


def _try(host: str, out: dict[str, str], connect_s: float, resolve: Resolve, connect: Connect) -> None:
    name, port = _split(host)
    try:
        addr = name if _IPV4.fullmatch(name) else resolve(name, port)
    except (OSError, UnicodeError):
        out[host] = "dns"
        return
    try:
        connect((addr, port), connect_s)
        out[host] = "ok"
    except OSError:
        out[host] = "tcp"


def probe(
    hosts: Iterable[str] | None = None,
    budget_s: float = 2.5,
    *,
    connect_s: float = 1.5,
    resolve: Resolve = _resolve,
    connect: Connect = _connect,
    clock: Callable[[], float] = time.time,
) -> Probe:
    t0 = time.monotonic()
    names = list(dict.fromkeys(hosts or NEUTRAL))
    every = [*names, IP_LITERAL]
    out: dict[str, str] = {}
    threads = [threading.Thread(target=_try, args=(h, out, connect_s, resolve, connect), daemon=True) for h in every]
    for t in threads:
        t.start()
    for t in threads:
        t.join(max(0.0, budget_s - (time.monotonic() - t0)))
    per_host = {h: out.get(h, "slow") for h in every}
    up = any(per_host[h] == "ok" for h in names)
    ip_up = per_host[IP_LITERAL] == "ok"
    why = "ok" if up else "dns" if ip_up and any(per_host[h] == "dns" for h in names) else "vendor" if ip_up else "offline"
    return Probe(up, ip_up, why, per_host, clock(), int((time.monotonic() - t0) * 1000))


def record(path: str | Path, result: Probe) -> Probe:
    prev = last(path)
    since = prev.since if prev is not None and prev.up == result.up and prev.since else result.at
    stored = Probe(result.up, result.ip_up, result.why, result.per_host, result.at, result.ms, since)
    row = _STORED.stamp(
        {
            "up": stored.up,
            "ip_up": stored.ip_up,
            "why": stored.why,
            "hosts": stored.per_host,
            "at": stored.at,
            "ms": stored.ms,
            "since": since,
        }
    )
    with contextlib.suppress(OSError, ValueError):
        atomic_write_text(Path(path), json.dumps(row), fsync=False)
    return stored


class _StoredProbe(TypedDict):
    up: bool
    ip_up: bool
    why: str
    hosts: dict[str, str]
    at: float
    ms: NotRequired[int]
    since: NotRequired[float | None]


def last(path: str | Path) -> Probe | None:
    try:
        d = cast("_StoredProbe", _STORED.read(json.loads(Path(path).read_text(encoding="utf-8"))))
        return Probe(d["up"], d["ip_up"], d["why"], dict(d["hosts"]), float(d["at"]), d.get("ms", 0), d.get("since"))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def cached(path: str | Path, fresh_s: float = 120, *, clock: Callable[[], float] = time.time) -> Probe | None:
    stored = last(path)
    return stored if stored is not None and clock() - stored.at <= fresh_s else None


@dataclass(frozen=True)
class View:
    up: bool | None
    since: float | None
    age_s: int | None


def view(stored: Probe | None, hosts: Iterable[str], now: float, fresh_s: float = 120) -> View:
    if stored is None:
        return View(None, None, None)
    age = int(now - stored.at)
    if now - stored.at > fresh_s:
        return View(None, stored.since, age)
    seen = [stored.per_host[h] for h in hosts if h in stored.per_host]
    return View(any(x == "ok" for x in seen) if seen else stored.up, stored.since, age)
