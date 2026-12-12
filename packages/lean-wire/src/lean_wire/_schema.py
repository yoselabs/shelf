"""The schema side of ``is_empty``: a field the wire leaves out is not ``required``.

A pydantic model says what a field *is*; the wire (``PruneEmpty``, ``prune_dict``) says when it is *not sent*. A JSON schema
or OpenAPI document written from the model alone calls an empty-able field required, so a client generated from it
rejects a correct reply. ``lean_required`` and ``lean_openapi`` drop those fields from ``required``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeAlias, cast

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, MutableMapping

Schema: TypeAlias = dict[str, object]  # one JSON-schema node


def _at_least_one(schema: Mapping[str, object], key: str) -> bool:
    bound = schema.get(key, 0)
    return isinstance(bound, int) and bound >= 1


def can_be_empty(schema: Mapping[str, object], defs: Mapping[str, Mapping[str, object]]) -> bool:
    """Whether a value of ``schema`` can be one the wire leaves out (``None``, ``""``, ``[]``, ``{}``: :func:`lean_wire.is_empty`).

    ``0`` and ``false`` are present values: a number, an integer, a boolean and an enum of words are never left out.
    ``defs`` resolves a ``$ref`` by the last segment of its pointer (``#/$defs/X`` and ``#/components/schemas/X`` alike)."""
    ref = schema.get("$ref")
    if isinstance(ref, str):
        return can_be_empty(defs[ref.rsplit("/", 1)[-1]], defs)
    if "anyOf" in schema or "oneOf" in schema:
        branches = cast("list[Schema]", schema.get("anyOf", schema.get("oneOf", [])))
        return any(can_be_empty(branch, defs) for branch in branches)
    if _at_least_one(schema, "minLength") or _at_least_one(schema, "minItems"):  # declared never empty
        return False
    if "const" in schema or "enum" in schema:
        words = cast("list[object]", schema.get("enum", [schema["const"]] if "const" in schema else []))
        return None in words or "" in words
    return schema.get("type") in ("string", "array", "object", "null") or "type" not in schema


def lean_required(nodes: Iterable[MutableMapping[str, object]], defs: Mapping[str, Mapping[str, object]]) -> None:
    """In place: drop from each object node's ``required`` every field whose value can be empty; no ``required`` left, no key."""
    for node in nodes:
        properties = cast("dict[str, Schema]", node.get("properties", {}))
        kept = [name for name in cast("list[str]", node.get("required", [])) if not can_be_empty(properties[name], defs)]
        if kept:
            node["required"] = kept
        else:
            node.pop("required", None)


def _reachable(node: object, schemas: Mapping[str, Schema], seen: set[str]) -> None:
    """Add to ``seen`` the name of every component schema ``node`` refers to, directly or through another."""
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
    """In place: :func:`lean_required` over every schema a ``200`` response of an OpenAPI document reaches.

    A request schema and the error envelope are not replies: what they require, they require."""
    schemas = cast("dict[str, Schema]", cast("Schema", document["components"])["schemas"])
    reachable: set[str] = set()
    for operations in cast("dict[str, Schema]", document["paths"]).values():
        for operation in cast("dict[str, Schema]", operations).values():
            _reachable(cast("Schema", operation["responses"])["200"], schemas, reachable)
    lean_required([schemas[name] for name in sorted(reachable)], schemas)
