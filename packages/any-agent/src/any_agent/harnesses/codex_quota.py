"""Discover the newest Codex quota evidence across native rollout dates."""

from __future__ import annotations

import json
import os
import selectors
import subprocess
import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from child_env import NotFound, allow, find
from stream_proc import StreamProcError, popen_registered, stop_tree

from any_agent._json import Json, obj
from any_agent.quota import QuotaReading, quota_windows

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

TIMEOUT = 10.0
LIMIT_IDS = ("codex", "codex_other", "codex_review")


def _response(child: subprocess.Popen[bytes], selector: selectors.BaseSelector, ident: int, deadline: float) -> dict[str, Json]:
    pending = b""
    while (remaining := deadline - time.monotonic()) > 0:
        if not selector.select(remaining):
            break
        if child.stdout is None or not (data := os.read(child.stdout.fileno(), 65536)):
            msg = "quota server ended before response"
            raise ValueError(msg)
        pending += data
        if len(pending) > 262144:
            msg = "quota response too large"
            raise ValueError(msg)
        while b"\n" in pending:
            line, pending = pending.split(b"\n", 1)
            message = obj(json.loads(line))
            if message.get("id") == ident:
                if "error" in message:
                    msg = "quota request refused"
                    raise ValueError(msg)
                return obj(message.get("result"))
    msg = "quota request timed out"
    raise TimeoutError(msg)


def _read_server(child: subprocess.Popen[bytes], deadline: float) -> tuple[QuotaReading, ...]:
    if child.stdin is None or child.stdout is None:
        return ()
    with selectors.DefaultSelector() as selector:
        selector.register(child.stdout, selectors.EVENT_READ)
        child.stdin.write(b'{"id":1,"method":"initialize","params":{"clientInfo":{"name":"any_agent_quota","version":"1"}}}\n')
        child.stdin.flush()
        _response(child, selector, 1, deadline)
        child.stdin.write(b'{"method":"initialized","params":{}}\n{"id":2,"method":"account/rateLimits/read","params":{}}\n')
        child.stdin.flush()
        result = _response(child, selector, 2, deadline)
    at = time.time()
    buckets = obj(result.get("rateLimitsByLimitId")) or {"codex": result.get("rateLimits")}
    if "codex" not in buckets and result.get("rateLimits"):
        buckets["codex"] = result.get("rateLimits")
    readings: list[QuotaReading] = []
    for ident in LIMIT_IDS:
        limits = obj(buckets.get(ident))
        windows: dict[str, Json] = {}
        for name in ("primary", "secondary"):
            window = obj(limits.get(name))
            windows[name] = {
                "used_percent": window.get("usedPercent"),
                "window_minutes": window.get("windowDurationMins"),
                "resets_at": window.get("resetsAt"),
            }
        # Reuse rollout validation; no account, credits or arbitrary vendor strings survive projection.
        readings.extend(
            QuotaReading(at=at, windows=reading.windows, source="codex" if ident == "codex" else f"codex:{ident}")
            for reading in quota_windows([{"timestamp": datetime.fromtimestamp(at, UTC).isoformat(), "payload": {"rate_limits": windows}}])
        )
    return tuple(readings)


def read_fresh(env: Mapping[str, str]) -> tuple[QuotaReading, ...]:
    """Read native plan limits without inference; unavailable, refused or malformed evidence yields no readings.

    Only Codex itself uses its login. A ten-second deadline bounds the handshake and read; the owned child is always reaped.
    """
    deadline = time.monotonic() + TIMEOUT
    safe_env = allow(env, ("PATH", "HOME", "CODEX_HOME", "TMPDIR", "LANG", "LC_*", "XDG_*"))
    try:
        exe = find("codex", safe_env)
        child, _identity = popen_registered(
            [str(exe.path), "app-server"],
            registered=lambda _: None,
            registration_timeout=TIMEOUT,
            env=safe_env,
            stderr=subprocess.DEVNULL,
        )
        with child:
            try:
                return _read_server(child, deadline)
            finally:
                stop_tree(child, grace=0, prove=0)
                child.wait()
    except (OSError, ValueError, NotFound, StreamProcError):  # lossy-ok: optional live evidence must not hide saved rollout evidence
        return ()


def read(root: Path, days: int) -> tuple[QuotaReading, ...]:
    """Newest quota report in the last populated dates, skipping unreadable rollouts."""
    if isinstance(days, bool) or days < 1:
        msg = "days must be a positive integer"
        raise ValueError(msg)
    files: list[tuple[float, Path]] = []
    for day in sorted(path for path in root.glob("*/*/*") if path.is_dir())[-days:]:
        for path in sorted(day.glob("rollout-*.jsonl")):
            try:
                files.append((path.stat().st_mtime, path))
            except OSError:  # lossy-ok: a vanished/unreadable rollout must not hide other quota evidence
                continue
    newest: QuotaReading | None = None
    newest_path = root
    for mtime, path in sorted(files, key=lambda file: file[0], reverse=True):
        # A report cannot postdate its file; equality can still change the original path-order tie winner.
        if newest is not None and mtime < newest.at:
            break
        try:
            reading = max(quota_windows(path), key=lambda reading: reading.at, default=None)
        except OSError:  # lossy-ok: discovery skips unreadable files; the explicit file reader still raises
            continue
        if reading is not None and (newest is None or reading.at > newest.at or (reading.at == newest.at and path < newest_path)):
            newest, newest_path = reading, path
    return (newest,) if newest is not None else ()
