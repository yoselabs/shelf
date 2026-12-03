"""The MCP-advertised schema of a tool, without what its absence already says.

A tool list is read on every connect, so each byte is paid by every agent. Dropped: a `null` default, a `false` default, an open
`additionalProperties: true`, the `null` alternative of an optional argument, and the `additionalProperties: false` of an object
inside an argument. The function still accepts an explicit null and still refuses a stray key (the refusal names it); only the
schema stops saying so. The API keeps the full schema: its generated types need the defaults.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from verbs._jsondoc import obj

if TYPE_CHECKING:
    from verbs._jsondoc import JsonObject

_NULL: dict[str, str] = {"type": "null"}


def lean(schema: JsonObject) -> JsonObject:
    """`schema` for the tool list."""
    return _open_nested(obj(_trim(schema)))


def _implied(key: str, value: object) -> bool:
    return (key == "default" and (value is None or value is False)) or (key == "additionalProperties" and value is True)


def _trim(schema: object) -> object:
    if isinstance(schema, dict):
        members = cast("dict[str, object]", schema)
        alternatives = members.get("anyOf")
        if isinstance(alternatives, list):
            kept = [a for a in cast("list[object]", alternatives) if a != _NULL]
            if len(kept) < len(alternatives):
                rest = {k: v for k, v in members.items() if k != "anyOf"}
                merged = kept[0] if len(kept) == 1 else {"anyOf": kept}
                return _trim({**cast("dict[str, object]", merged), **rest} if isinstance(merged, dict) else rest)
        return {k: _trim(v) for k, v in members.items() if not _implied(k, v)}
    if isinstance(schema, list):
        return [_trim(v) for v in cast("list[object]", schema)]
    return schema


def _open_nested(schema: JsonObject) -> JsonObject:
    def strip(node: object) -> object:
        if isinstance(node, dict):
            return {k: strip(v) for k, v in node.items() if not (k == "additionalProperties" and v is False)}
        if isinstance(node, list):
            return [strip(v) for v in node]
        return node

    return {k: (strip(v) if k in {"properties", "$defs"} else v) for k, v in schema.items()}
