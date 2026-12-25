from __future__ import annotations

from datetime import UTC, datetime

_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def utc_stamp(now: datetime) -> str:
    if now.tzinfo is None:
        message = "utc_stamp needs an aware datetime, got a naive one"
        raise ValueError(message)
    return now.astimezone(UTC).strftime(_FORMAT)


def parse_stamp(text: str) -> datetime:
    message = f"not a stored stamp (want YYYY-MM-DDTHH:MM:SSZ): {text!r}"
    try:
        parsed = datetime.strptime(text, _FORMAT).replace(tzinfo=UTC)
    except ValueError as exc:
        raise ValueError(message) from exc
    if utc_stamp(parsed) != text:
        raise ValueError(message)
    return parsed
