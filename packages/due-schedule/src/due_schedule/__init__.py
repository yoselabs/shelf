from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta

from croniter import croniter

log = logging.getLogger(__name__)

_INTERVAL_RE = re.compile(r"^(\d+)([smhd])$")
_UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def parse_interval(spec: str | None) -> timedelta | None:
    if not spec:
        return None
    token = spec.strip()
    match = _INTERVAL_RE.match(token)
    if match is None:
        return None
    count = int(match.group(1))
    if count <= 0:
        return None
    try:
        return timedelta(seconds=count * _UNIT_SECONDS[match.group(2)])
    except OverflowError:
        return None


def is_cron_like(spec: str | None) -> bool:
    if not spec:
        return False
    token = spec.strip()
    return " " in token or "*" in token or "/" in token


def is_valid_cron(spec: str | None) -> bool:
    if not spec:
        return False
    return croniter.is_valid(spec.strip())


def is_due(interval: timedelta, last_run_at: datetime | None, now: datetime) -> bool:
    if last_run_at is None:
        return True
    return now - last_run_at >= interval


def cron_is_due(spec: str, last_run_at: datetime | None, now: datetime) -> bool:
    base = last_run_at or now
    try:
        next_fire = croniter(spec.strip(), base).get_next(datetime)
    except (ValueError, KeyError):
        log.debug("job schedule %r is not a valid cron expression; skipping", spec)
        return False
    return next_fire <= now


def schedule_is_due(spec: str | None, last_run_at: datetime | None, now: datetime) -> bool:
    if not spec:
        return False
    interval = parse_interval(spec)
    if interval is not None:
        return is_due(interval, last_run_at, now)
    if is_cron_like(spec):
        return cron_is_due(spec, last_run_at, now)
    log.debug("job schedule %r is neither a valid interval nor cron; skipping", spec)
    return False


__all__ = [
    "cron_is_due",
    "is_cron_like",
    "is_due",
    "is_valid_cron",
    "parse_interval",
    "schedule_is_due",
]
