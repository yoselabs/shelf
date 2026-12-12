"""Bounded public update checks and a disposable per-harness cache; never executes an updater."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from pathlib import Path

import stream_proc
from app_dirs import cache_dir
from atomic_io import atomic_write_json

from any_agent._json import Json, obj, opt_str
from any_agent.pin import parse_version
from any_agent.version import HarnessVersion, harness_version

SOURCES = {
    "codex": "https://registry.npmjs.org/@openai/codex/latest",
    "opencode": "https://registry.npmjs.org/opencode-ai/latest",
    "pi": "https://registry.npmjs.org/@earendil-works/pi-coding-agent/latest",
    # The native installer's read-only update check; `claude update` itself also installs.
    "claude": "https://downloads.claude.ai/claude-code-releases/latest",
}
type FetchVersion = Callable[[str, Mapping[str, str], float], str | None]


def fetch_latest(kind: str, env: Mapping[str, str], timeout: float) -> str | None:
    """Public release metadata, or None offline. curl's total deadline includes DNS and redirects."""
    source = SOURCES.get(kind)
    if source is None:
        return None
    try:
        result = stream_proc.capture(["curl", "-q", "-fsSL", "--max-time", str(timeout), source], env=env, timeout=timeout + 0.1)
    except OSError:
        return None
    if result.exit != 0 or result.timed_out:
        return None
    try:
        raw: Json = json.loads(result.text) if kind != "claude" else result.text.strip()
    except ValueError:
        return None
    value = opt_str(raw) if kind == "claude" else opt_str(obj(raw).get("version"))
    return value if value and parse_version(value) == value else None


def _cached(path: Path, now: float, ttl: float) -> tuple[bool, str | None]:
    try:
        raw: Json = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False, None
    row = obj(raw)
    stamp = row.get("checked")
    fresh = isinstance(stamp, int | float) and not isinstance(stamp, bool) and 0 <= now - stamp < ttl
    return fresh, opt_str(row.get("latest"))


def _store(path: Path, checked: float, latest: str | None) -> bool:
    try:
        atomic_write_json(path, {"checked": checked, "latest": latest}, fsync=False)
    except OSError:
        return False
    return True


def check_version(
    kind: str,
    installed: str | None,
    env: Mapping[str, str],
    *,
    fetch: FetchVersion = fetch_latest,
    now: Callable[[], float] = time.time,
    ttl: float = 3600.0,
    timeout: float = 1.0,
) -> HarnessVersion:
    """One-hour cache, including offline misses. Cache failures never affect readiness; unexpected fetcher failures propagate."""
    if kind not in SOURCES:
        return harness_version(kind, installed, None)
    path = cache_dir("any-agent", env=env, home=Path(env["HOME"]) if env.get("HOME") else None) / f"{kind}-version.json"
    checked = now()
    fresh, latest = _cached(path, checked, ttl)
    if not fresh:
        latest = fetch(kind, env, timeout)
        _store(path, checked, latest)
    return harness_version(kind, installed, latest)
