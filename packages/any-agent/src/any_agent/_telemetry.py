"""Complete vendor JSONL records and timestamps; malformed records are absent evidence."""

from __future__ import annotations

import json
import math
from datetime import datetime
from typing import TYPE_CHECKING

from any_agent._json import Json, obj

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


def records(path: Path) -> Iterator[dict[str, Json]]:
    with path.open("rb") as stream:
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
        # A vendor timestamp without an offset must not depend on the reader's local timezone.
        return finite(when.timestamp()) if when.tzinfo is not None else None
    except (ValueError, OverflowError, OSError):
        return None


def payload(event: dict[str, Json]) -> dict[str, Json]:
    return obj(event.get("payload")) if event.get("type") == "event_msg" or "payload" in event else event
