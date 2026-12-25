from __future__ import annotations

import math
import time
from datetime import UTC, datetime

__all__ = ["fmt_dur", "fmt_span", "fmt_until", "fmt_utc", "fmt_utc_human", "human_count", "parse_until", "to_epoch"]

_MINUTE = 60
_HOUR = 3600
_DAY = 86400
_MS_THRESHOLD = 1e11
_UNIT_SECONDS = {"m": _MINUTE, "h": _HOUR, "d": _DAY}


def fmt_dur(ms: int) -> str:
    if ms < 1000:
        return f"{ms}ms"
    if ms < 7000:
        return f"{ms / 1000:.1f}s"
    if ms < 60_000:
        return f"{ms // 1000}s"
    minutes, sec = divmod(ms // 1000, 60)
    return f"{minutes}m{sec:02d}s"


def fmt_utc(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def fmt_utc_human(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


def fmt_span(seconds: float) -> str:
    whole = max(int(seconds), 0)
    days, rest = divmod(whole, _DAY)
    hours, rest = divmod(rest, _HOUR)
    minutes = rest // _MINUTE
    if days:
        return f"{days}d{hours}h"
    if hours:
        return f"{hours}h{minutes:02d}m"
    return f"{minutes}m"


def fmt_until(when: float, *, now: float | None = None) -> str:
    remaining = when - (time.time() if now is None else now)
    if int(remaining) <= 0:
        return "now"
    return fmt_span(remaining)


def human_count(n: float) -> str:
    sign = "-" if n < 0 else ""
    mag = abs(n)
    thousands = round(mag / 1e3)
    if mag >= 1e6 or thousands >= 1000:
        return f"{sign}{mag / 1e6:.1f}M"
    if mag >= 1e3:
        return f"{sign}{thousands}k"
    return f"{sign}{int(mag)}"


def to_epoch(value: object) -> float | None:
    if value is None or value == "" or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        if not math.isfinite(number):
            return None
        return number / 1000.0 if number > _MS_THRESHOLD else number
    try:
        return datetime.fromisoformat(str(value).strip()).timestamp()
    except ValueError:
        return None


def parse_until(value: object, now: float) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if len(text) > 2 and text[0] == "+" and text[-1] in _UNIT_SECONDS and text[1:-1].isascii() and text[1:-1].isdigit():
        try:
            return now + int(text[1:-1]) * _UNIT_SECONDS[text[-1]]
        except OverflowError:
            return None
    try:
        return to_epoch(float(text))
    except ValueError:
        return to_epoch(text)
