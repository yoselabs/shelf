from __future__ import annotations

from typing import TYPE_CHECKING, TypeAlias, cast

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, MutableMapping

Schema: TypeAlias = dict[str, object]


def _at_least_one(schema: Mapping[str, object], key: str) -> bool:
    bound = schema.get(key, 0)
    return isinstance(bound, int) and bound >= 1


def can_be_empty(schema: Mapping[str, object], defs: Mapping[str, Mapping[str, object]]) -> bool:
    ref = schema.get("$ref")
    if isinstance(ref, str):
        return can_be_empty(defs[ref.rsplit("/", 1)[-1]], defs)
    if "anyOf" in schema or "oneOf" in schema:
        branches = cast("list[Schema]", schema.get("anyOf", schema.get("oneOf", [])))
        return any(can_be_empty(branch, defs) for branch in branches)
    if _at_least_one(schema, "minLength") or _at_least_one(schema, "minItems"):
        return False
    if "const" in schema or "enum" in schema:
        words = cast("list[object]", schema.get("enum", [schema["const"]] if "const" in schema else []))
        return None in words or "" in words
    return schema.get("type") in ("string", "array", "object", "null") or "type" not in schema


def lean_required(nodes: Iterable[MutableMapping[str, object]], defs: Mapping[str, Mapping[str, object]]) -> None:
    for node in nodes:
        properties = cast("dict[str, Schema]", node.get("properties", {}))
        kept = [name for name in cast("list[str]", node.get("required", [])) if not can_be_empty(properties[name], defs)]
        if kept:
            node["required"] = kept
        else:
            node.pop("required", None)


def _reachable(node: object, schemas: Mapping[str, Schema], seen: set[str]) -> None:
    if isinstance(node, dict):
        children = cast("dict[str, object]", node)
        ref = children.get("$ref")
        if isinstance(ref, str) and (name := ref.rsplit("/", 1)[-1]) not in seen:
            seen.add(name)
            _reachable(schemas[name], schemas, seen)
        for value in children.values():
            _reachable(value, schemas, seen)
    elif isinstance(node, list):
        for item in cast("list[object]", node):
            _reachable(item, schemas, seen)


def lean_openapi(document: Schema) -> None:
    schemas = cast("dict[str, Schema]", cast("Schema", document["components"])["schemas"])
    reachable: set[str] = set()
    for operations in cast("dict[str, Schema]", document["paths"]).values():
        for operation in cast("dict[str, Schema]", operations).values():
            _reachable(cast("Schema", operation["responses"])["200"], schemas, reachable)
    lean_required([schemas[name] for name in sorted(reachable)], schemas)
