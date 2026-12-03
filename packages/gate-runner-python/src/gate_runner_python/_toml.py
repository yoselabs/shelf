"""Reading parsed TOML as foreign data: each helper answers an empty value for the wrong shape."""

from __future__ import annotations

from typing import cast


def table(value: object) -> dict[str, object]:
    """``value`` if it is a TOML table, else an empty one."""
    return cast("dict[str, object]", value) if isinstance(value, dict) else {}


def items(value: object) -> list[object]:
    """``value`` if it is a TOML array, else none."""
    return value if isinstance(value, list) else []


def strs(value: object) -> tuple[str, ...]:
    """The strings of a TOML array; anything else reads as none."""
    return tuple(i for i in items(value) if isinstance(i, str))
