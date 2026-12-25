from __future__ import annotations

from typing import TypeAlias, cast

JsonObject: TypeAlias = dict[str, object]


def obj(value: object) -> JsonObject:
    return cast("JsonObject", value) if isinstance(value, dict) else {}


def seq(value: object) -> list[object]:
    return cast("list[object]", value) if isinstance(value, list) else []
