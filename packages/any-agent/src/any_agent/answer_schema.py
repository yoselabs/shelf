"""The strict structured-output schema of an answer, made from the pydantic model that decodes it, and the checker that proves one.

Strict response formats (OpenAI's, which Codex forwards; Claude's `--json-schema`) take a plain object at the root with every property
required, no extra keys, and a short list of keywords. `strict_schema(Model)` rewrites pydantic's `model_json_schema` to that shape;
`strict_problems(schema)` lists where a schema (this or a hand-written one) leaves it. Bounds and cross-field rules stay in the decoder.
"""

from collections.abc import Mapping, Sequence

from pydantic import BaseModel

from any_agent._json import Json

type Schema = dict[str, Json]

# the keywords a strict format accepts below the root
ALLOWED = frozenset({"type", "properties", "required", "additionalProperties", "enum", "pattern", "items", "description", "anyOf"})
# and the ones it refuses at the root, where only a plain object goes
ROOT_FORBIDDEN = frozenset({"oneOf", "anyOf", "allOf", "enum", "not", "if", "then", "else", "const", "$ref", "$defs"})


def strict_schema(model: type[BaseModel]) -> Schema:
    """The strict schema of `model`: references inlined, every object closed with all its properties required, `const` as a one-value
    `enum`, only the allowed keywords kept (titles and defaults dropped)."""
    full = model.model_json_schema()
    defs = full.get("$defs")
    return _node(full, defs if isinstance(defs, dict) else {})


def _children(value: Json) -> list[Json]:
    return list(value) if isinstance(value, list) else []


def _node(node: Mapping[str, Json], defs: Mapping[str, Json]) -> Schema:
    ref = node.get("$ref")
    if isinstance(ref, str):
        target = defs[ref.rsplit("/", 1)[-1]]
        return _node(target if isinstance(target, dict) else {}, defs)
    out: Schema = {}
    for key, value in node.items():
        if key == "const":
            out["enum"] = [value]
        elif key == "properties" and isinstance(value, dict):
            out[key] = {name: _node(child if isinstance(child, dict) else {}, defs) for name, child in value.items()}
        elif key == "items" and isinstance(value, dict):
            out[key] = _node(value, defs)
        elif key == "anyOf":
            out[key] = [_node(child if isinstance(child, dict) else {}, defs) for child in _children(value)]
        elif key in ALLOWED:
            out[key] = value
    if out.get("type") == "object":
        props = out.get("properties")
        kept: Schema = props if isinstance(props, dict) else {}
        out["properties"] = kept
        out["required"] = list(kept)
        out["additionalProperties"] = False
    return out


def strict_problems(schema: Mapping[str, Json]) -> list[str]:
    """Where `schema` is not a strict answer schema; empty when it is."""
    problems = [f"root: {key} is not allowed at the root" for key in sorted(ROOT_FORBIDDEN & set(schema))]
    if schema.get("type") != "object":
        problems.append("root: must be a plain object")
    for path, node in _nodes("root", schema):
        problems += [f"{path}: {key} is not an allowed keyword" for key in sorted(set(node) - ALLOWED - {"$schema"})]
        if node.get("type") == "object":
            props, required = node.get("properties"), node.get("required")
            if node.get("additionalProperties") is not False:
                problems.append(f"{path}: additionalProperties must be false")
            if not isinstance(props, Mapping) or not isinstance(required, Sequence) or set(required) != set(props):
                problems.append(f"{path}: every property must be required")
    return problems


def _nodes(path: str, node: object) -> list[tuple[str, Mapping[str, Json]]]:
    """Every schema node: the root, each property schema, each array item schema and each union alternative."""
    if not isinstance(node, Mapping):
        return []
    found = [(path, node)]
    props = node.get("properties")
    for name, child in props.items() if isinstance(props, Mapping) else ():
        found += _nodes(f"{path}.{name}", child)
    found += _nodes(f"{path}[]", node.get("items"))
    alternatives = node.get("anyOf")
    for index, child in enumerate(alternatives if isinstance(alternatives, Sequence) else ()):
        found += _nodes(f"{path}|{index}", child)
    return found
