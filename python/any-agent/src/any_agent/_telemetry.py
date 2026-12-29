from __future__ import annotations

import importlib
import io
import json
import math
from datetime import datetime
from typing import TYPE_CHECKING

from any_agent._json import Json, obj

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path
    from typing import IO


def opened(path: Path) -> IO[bytes]:
    if path.suffix != ".zst":
        return path.open("rb")
    try:
        zstd = importlib.import_module("compression.zstd")
    except ImportError as exc:
        msg = f"compressed rollout {path.name} needs compression.zstd (Python 3.14)"
        raise OSError(msg) from exc
    try:
        return io.BytesIO(zstd.decompress(path.read_bytes()))
    except (zstd.ZstdError, EOFError) as exc:
        msg = f"compressed rollout {path.name} is corrupt"
        raise OSError(msg) from exc


def records(path: Path) -> Iterator[dict[str, Json]]:
    with opened(path) as stream:
        for line in stream:
            if line.endswith(b"\n"):
                yield decode(line)


def decode(line: bytes) -> dict[str, Json]:
    try:
        return obj(json.loads(line))
    except ValueError:
        return {}


def finite(value: Json) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def timestamp(value: Json) -> float | None:
    if not isinstance(value, str):
        return None
    try:
        when = datetime.fromisoformat(value)
        return finite(when.timestamp()) if when.tzinfo is not None else None
    except (ValueError, OverflowError, OSError):
        return None


def payload(event: dict[str, Json]) -> dict[str, Json]:
    return obj(event.get("payload")) if event.get("type") == "event_msg" or "payload" in event else event
