from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta

_PARTIAL = re.compile(r"^(?P<y>\d{4})(?:-(?P<m>\d{2})(?:-(?P<d>\d{2}))?)?$")
_INSTANT = timedelta(seconds=1)
_DAY = timedelta(days=1)
_MONTH_MAX = timedelta(days=31)
_INSTANT_MIN_LEN = 11


def _utc(value: datetime) -> datetime:
    if value.tzinfo is not None:
        value = value.astimezone(UTC).replace(tzinfo=None)
    return value.replace(microsecond=0)


def _month_after(year: int, month: int) -> datetime:
    return datetime(year + (month == 12), month % 12 + 1, 1)  # noqa: DTZ001


def _partial(text: str) -> tuple[datetime, datetime] | None:
    m = _PARTIAL.match(text)
    if m is None:
        return None
    year = int(m["y"])
    try:
        if m["d"]:
            lo = datetime(year, int(m["m"]), int(m["d"]))  # noqa: DTZ001
            return lo, lo + _DAY
        if m["m"]:
            month = int(m["m"])
            return datetime(year, month, 1), _month_after(year, month)  # noqa: DTZ001
    except ValueError:
        return None
    return datetime(year, 1, 1), datetime(year + 1, 1, 1)  # noqa: DTZ001


def _instant(text: str) -> tuple[datetime, datetime] | None:
    if len(text) < _INSTANT_MIN_LEN:
        return None
    try:
        lo = _utc(datetime.fromisoformat(text))
    except ValueError:
        return None
    return lo, lo + _INSTANT


def interval(value: object) -> tuple[datetime, datetime] | None:
    if isinstance(value, datetime):
        lo = _utc(value)
        return lo, lo + _INSTANT
    if isinstance(value, date):
        lo = datetime(value.year, value.month, value.day)  # noqa: DTZ001
        return lo, lo + _DAY
    if not isinstance(value, str):
        return None
    text = value.strip()
    return _partial(text) or _instant(text)


def format_interval(lo: datetime, hi: datetime) -> str:
    width = hi - lo
    if width <= _INSTANT:
        return lo.strftime("%Y-%m-%dT%H:%M:%SZ")
    if width <= _DAY:
        return lo.strftime("%Y-%m-%d")
    if width <= _MONTH_MAX:
        return lo.strftime("%Y-%m")
    return lo.strftime("%Y")


__all__ = ["format_interval", "interval"]
