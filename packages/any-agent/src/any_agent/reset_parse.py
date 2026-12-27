import contextlib
import datetime as dt
import re
import time
from collections.abc import Callable, Mapping

from any_agent._json import Json

RESET_LADDER_MIN = (15, 30, 60)
RESET_AT_RE = re.compile(
    r"(?:reset(?:s)?|resume(?:s)?|available|renews?|until|try again|retry)\s*(?:at|on|after|:)?\s*"
    r"(\d{4}-\d\d-\d\d)[T ](\d\d:\d\d(?::\d\d)?)(?:\.\d+)?\s*(Z\b|UTC\b|GMT\b|[+-]\d\d:?\d\d\b)?",
    re.IGNORECASE,
)
RETRY_AFTER_RE = re.compile(
    r"retry[- ]after\W{0,3}\s*(\d+(?:\.\d+)?)\b(?!\s*[-:/]\d)"
    r"|retry[- ]after\W{0,3}\s*([A-Z][a-z]{2}, \d\d [A-Z][a-z]{2} \d{4} [\d:]{8} GMT)",
    re.IGNORECASE,
)
IN_RE = re.compile(
    r"\bin\s+(?:about\s+|around\s+)?(\d+(?:\.\d+)?)\s*(days?|d|hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b(?:\s*(?:and\s*)?(\d+)\s*(minutes?|mins?|m)\b)?",
    re.IGNORECASE,
)
TRY_AT_RE = re.compile(r"try again at (\d{1,2}):(\d{2})\s*([AP]M)?", re.IGNORECASE)
TRY_ON_RE = re.compile(r"try again at ([A-Z][a-z]{2}) (\d{1,2})(?:st|[nr]d|th), (\d{4}) (\d{1,2}):(\d{2}) ([AP]M)", re.IGNORECASE)
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
UNIT_S = {"d": 86400, "h": 3600, "m": 60, "s": 1}


def _ok(at: float | None, t: float) -> float | None:
    return at if at and t < at <= t + 40 * 86400 else None


def _dated(m: re.Match[str], t: float) -> tuple[float | None, str | None]:
    at = None
    with contextlib.suppress(ValueError):
        hour = int(m.group(4)) % 12 + (12 if m.group(6).upper() == "PM" else 0)
        month = MONTHS.index(m.group(1).lower()) + 1
        at = _ok(time.mktime((int(m.group(3)), month, int(m.group(2)), hour, int(m.group(5)), 0, 0, 0, -1)), t)
    return (at, "local " + (time.tzname[time.localtime(at).tm_isdst > 0] or "")) if at else (None, None)


def _wall(msg: str, t: float) -> tuple[float | None, str | None] | None:
    m = TRY_ON_RE.search(msg)
    if m:
        return _dated(m, t)
    m = TRY_AT_RE.search(msg)
    if not m:
        return None
    h, mi = int(m.group(1)) % 12 if m.group(3) else int(m.group(1)), int(m.group(2))
    h += 12 if (m.group(3) or "").upper() == "PM" else 0
    wall = dt.datetime.fromtimestamp(t).astimezone().replace(tzinfo=None, hour=h % 24, minute=mi, second=0, microsecond=0)
    if wall.astimezone().timestamp() <= t:
        wall += dt.timedelta(days=1)
    at = wall.astimezone().timestamp()
    return at, "local " + (time.tzname[time.localtime(at).tm_isdst > 0] or "")


def parse_reset(msg: str | None, t: float) -> tuple[float | None, str | None]:
    msg = msg or ""
    m = RETRY_AFTER_RE.search(msg)
    if m:
        at = _ok(t + float(m.group(1)), t) if m.group(1) else None
        if m.group(2):
            with contextlib.suppress(TypeError, ValueError):
                at = _ok(dt.datetime.strptime(m.group(2), "%a, %d %b %Y %H:%M:%S GMT").replace(tzinfo=dt.UTC).timestamp(), t)
        if at:
            return at, None
    m = RESET_AT_RE.search(msg)
    if m:
        day, clock, zone = m.group(1), m.group(2), (m.group(3) or "")
        z = zone.upper().replace("GMT", "UTC")
        with contextlib.suppress(ValueError):
            naive = dt.datetime.fromisoformat(f"{day}T{clock if clock.count(':') == 2 else clock + ':00'}")
            if not z:
                at = _ok(naive.timestamp(), t)
                if at:
                    return at, "local " + (time.tzname[time.localtime(at).tm_isdst > 0] or "")
            else:
                off = dt.UTC if z in ("Z", "UTC") else dt.timezone(dt.timedelta(hours=int(z[:3]), minutes=int(z[0] + z[-2:])))
                at = _ok(naive.replace(tzinfo=off).timestamp(), t)
                if at:
                    return at, "UTC" if z in ("Z", "UTC") else z
    wall = _wall(msg, t)
    if wall:
        return wall
    m = IN_RE.search(msg)
    if m:
        secs = float(m.group(1)) * UNIT_S[m.group(2)[0].lower()] + (int(m.group(3)) * 60 if m.group(3) else 0)
        at = _ok(t + secs, t)
        if at:
            return at, None
    return None, None


def limit_until(
    msg: str | None, t: float, d: Mapping[str, Json], reset: Callable[[], float | None] | None = None, guess_n: int = 0
) -> tuple[float, str, str | None]:
    at, zone = parse_reset(msg, t)
    if at:
        return at, "vendor", zone
    at = reset() if reset else None
    if at and at > t:
        return at, "vendor", None
    soonest = d.get("limit_reset")
    if isinstance(soonest, int | float) and soonest > t:
        return soonest, "guess", None
    return t + RESET_LADDER_MIN[min(guess_n, len(RESET_LADDER_MIN) - 1)] * 60, "guess", None
