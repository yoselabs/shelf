from __future__ import annotations

from typing import cast


def table(value: object) -> dict[str, object]:
    return cast("dict[str, object]", value) if isinstance(value, dict) else {}


def items(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def strs(value: object) -> tuple[str, ...]:
    return tuple(i for i in items(value) if isinstance(i, str))
