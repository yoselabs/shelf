"""The OpenAPI 3.1 document, byte-deterministic: sorted keys, schemas hoisted into `components`."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from a2effect import ErrorEnvelope
from pydantic import TypeAdapter

if TYPE_CHECKING:
    from verbs._ops import Operation

REF = "#/components/schemas/{model}"


def build(ops: list[Operation], *, title: str, version: str, prefix: str = "/v1") -> dict[str, Any]:  # Any: a JSON document
    schemas: dict[str, Any] = {}
    _add(schemas, "ErrorEnvelope", ErrorEnvelope.model_json_schema(ref_template=REF))
    problem = {
        "description": "A typed error",
        "content": {"application/problem+json": {"schema": {"$ref": REF.format(model="ErrorEnvelope")}}},
    }
    paths: dict[str, Any] = {}
    for op in ops:
        args = json.loads(json.dumps(op.args))
        _add(schemas, f"{op.id}_args", args)
        reply = TypeAdapter(op.returns).json_schema(mode="serialization", ref_template=REF)
        if "$ref" not in reply and "title" in reply:  # a model at the root of a reply is a component like any other
            _add(schemas, reply["title"], reply)
            reply = {"$ref": REF.format(model=reply["title"])}
        else:
            for name, node in reply.pop("$defs", {}).items():
                _add(schemas, name, node)
        responses = {
            "200": {"description": "The reply", "content": {"application/json": {"schema": reply}}},
            "4XX": problem,
            "5XX": problem,
        }
        base: dict[str, Any] = {"description": op.description, "responses": responses}
        if op.group:
            base["tags"] = [op.group]
        post = base | {
            "operationId": op.id + ("_post" if op.get else ""),
            "requestBody": {"required": True, "content": {"application/json": {"schema": {"$ref": REF.format(model=f"{op.id}_args")}}}},
        }
        item: dict[str, Any] = {"post": post}
        if op.get:
            query = [
                {"name": n, "in": "query", "required": n in args.get("required", []), "schema": s} for n, s in args["properties"].items()
            ]
            fresh = {"304": {"description": "The client's copy is current"}}
            item["get"] = base | {"operationId": op.id, "parameters": query, "responses": responses | fresh}
        paths[f"{prefix}/{op.id}"] = item
    return {
        "openapi": "3.1.0",
        "info": {"title": title, "version": version},
        "paths": paths,
        "components": {"schemas": schemas},
    }


def dumps(spec: dict[str, Any]) -> bytes:  # Any: a JSON document
    return (json.dumps(spec, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def _add(schemas: dict[str, Any], name: str, node: dict[str, Any]) -> None:  # Any: a JSON Schema
    """Hoist a schema and its `$defs` into the components; a name given two different schemas is an error, not an overwrite."""
    for def_name, def_node in node.pop("$defs", {}).items():
        _add(schemas, def_name, def_node)
    text = json.dumps(node).replace("#/$defs/", "#/components/schemas/")
    if name in schemas and schemas[name] != json.loads(text):
        msg = f"two different schemas are named {name!r}"
        raise ValueError(msg)
    schemas[name] = json.loads(text)
