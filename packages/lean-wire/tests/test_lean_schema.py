"""lean_required / lean_openapi: a field the wire leaves out is not required in the schema a client is built from."""

from __future__ import annotations

from typing import cast

from lean_wire import can_be_empty, lean_openapi, lean_required, prune_dict

DEFS: dict[str, dict[str, object]] = {
    "Tags": {"type": "array", "items": {"type": "string"}},
    "Words": {"type": "string", "enum": ["a", "b"]},
    "Blank": {"type": "string", "enum": ["", "x"]},
}


def test_what_the_wire_leaves_out_can_be_empty() -> None:
    cases: list[dict[str, object]] = [
        {"type": "string"},
        {"type": "array"},
        {"type": "object"},
        {"type": "null"},
        {},
        {"$ref": "#/$defs/Tags"},
        {"anyOf": [{"type": "integer"}, {"type": "null"}]},
        {"$ref": "#/$defs/Blank"},
        {"const": None},
        {"const": ""},
    ]
    for schema in cases:
        assert can_be_empty(schema, DEFS), schema


def test_zero_false_and_a_word_out_of_a_fixed_few_are_present_values() -> None:
    cases: list[dict[str, object]] = [
        {"type": "integer"},
        {"type": "number"},
        {"type": "boolean"},
        {"$ref": "#/$defs/Words"},
        {"const": "x"},
        {"type": "string", "minLength": 1},
        {"type": "array", "minItems": 1},
        {"anyOf": [{"type": "integer"}, {"type": "boolean"}]},
    ]
    for schema in cases:
        assert not can_be_empty(schema, DEFS), schema


def test_the_schema_agrees_with_the_predicate_the_wire_prunes_by() -> None:
    sent = prune_dict({"n": 0, "ok": False, "s": "", "l": [], "d": {}, "x": None})
    assert set(sent) == {"n", "ok"}
    assert not can_be_empty({"type": "integer"}, DEFS)
    assert not can_be_empty({"type": "boolean"}, DEFS)


def test_lean_required_keeps_what_is_always_sent_and_drops_the_key_when_nothing_is_left() -> None:
    node: dict[str, object] = {
        "properties": {"id": {"type": "string", "minLength": 1}, "tags": {"type": "array"}},
        "required": ["id", "tags"],
    }
    only_empty: dict[str, object] = {"properties": {"tags": {"type": "array"}}, "required": ["tags"]}
    lean_required([node, only_empty], DEFS)
    assert node["required"] == ["id"]
    assert "required" not in only_empty


def _operation(schema: dict[str, object]) -> dict[str, object]:
    return {"get": {"responses": {"200": {"content": {"application/json": {"schema": schema}}}}}}


def test_lean_openapi_changes_what_a_200_reaches_and_leaves_requests_and_errors_alone() -> None:
    document: dict[str, object] = {
        "paths": {"/v1/read": _operation({"$ref": "#/components/schemas/Reply"})},
        "components": {
            "schemas": {
                "Reply": {
                    "type": "object",
                    "properties": {"id": {"type": "string", "minLength": 1}, "inner": {"$ref": "#/components/schemas/Inner"}},
                    "required": ["id", "inner"],
                },
                "Inner": {
                    "type": "object",
                    "properties": {"names": {"type": "array"}, "n": {"type": "integer"}},
                    "required": ["names", "n"],
                },
                "read_args": {"type": "object", "properties": {"q": {"type": "string"}}, "required": ["q"]},
                "ErrorEnvelope": {"type": "object", "properties": {"message": {"type": "string"}}, "required": ["message"]},
            }
        },
    }
    lean_openapi(document)
    schemas = cast("dict[str, dict[str, object]]", cast("dict[str, object]", document["components"])["schemas"])
    assert schemas["Reply"]["required"] == ["id"]  # `inner` is an object: the wire leaves out an empty one
    assert schemas["Inner"]["required"] == ["n"]
    assert schemas["read_args"]["required"] == ["q"]
    assert schemas["ErrorEnvelope"]["required"] == ["message"]
