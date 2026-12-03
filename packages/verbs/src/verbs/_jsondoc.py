"""The JSON document type verbs passes around: an argument set, a JSON Schema, an OpenAPI document, an error envelope.

`object` values, not pydantic's recursive `JsonValue`: a JSON Schema is open (any keyword, any nesting) and the readers narrow with
`isinstance` either way, while `JsonValue` also rejects a plain nested `dict[str, dict[str, str]]` (invariance) and made ~40 sites worse.
"""

from __future__ import annotations

from typing import TypeAlias, cast

JsonObject: TypeAlias = dict[str, object]


def obj(value: object) -> JsonObject:
    """`value` when it is a JSON object, else an empty one (a schema without that keyword)."""
    return cast("JsonObject", value) if isinstance(value, dict) else {}


def seq(value: object) -> list[object]:
    """`value` when it is a JSON array, else an empty one."""
    return cast("list[object]", value) if isinstance(value, list) else []
