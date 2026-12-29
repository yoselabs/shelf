from __future__ import annotations

from datetime import date


def reason_of(entry: object) -> str:
    text = entry.get("reason") if isinstance(entry, dict) else entry
    return text if isinstance(text, str) else ""


def until_of(entry: object) -> date | None:
    until = entry.get("until") if isinstance(entry, dict) else None
    return until if isinstance(until, date) else None


def lapsed(entry: object, today: date) -> str | None:
    until = until_of(entry)
    return f"ran out on {until}" if until is not None and today > until else None
