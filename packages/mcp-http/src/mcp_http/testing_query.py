"""Test helper: every GET operation of a server round-trips its arguments through the query string, in any argument order."""

from __future__ import annotations

import itertools
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

from fastmcp.tools import FunctionTool
from starlette.datastructures import QueryParams

from mcp_http._ops import operations
from mcp_http._routes import MAX_QUERY

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from fastmcp import FastMCP

Args = dict[str, Any]  # Any: the JSON scalars a flat read takes


def encode_query(args: Mapping[str, Any]) -> str:  # Any: JSON scalars
    """The canonical query string of `args`: names sorted, booleans `true`/`false`; the same arguments are the same URL."""
    return urlencode([(k, _text(v)) for k, v in sorted(args.items())])


def decode_query(query: str, schema: Mapping[str, Any]) -> Args:  # Any: a JSON Schema
    """The arguments a query string says, each value read as the type `schema` gives its name."""
    props = schema.get("properties", {})
    return {k: _read(v, props[k]) for k, v in QueryParams(query).multi_items()}


async def assert_query_round_trip(
    server: FastMCP,
    *,
    examples: Mapping[str, Sequence[Args]] | None = None,
    encode: Callable[[Args], str] = encode_query,
) -> list[str]:
    """For every GET operation: its arguments encode to a URL that decodes to the same arguments and does not change when the
    arguments are given in another order. Arguments come from the operation's schema (awkward text, edge numbers, both
    booleans) and from `examples` (operation id to argument dicts); `encode` is the client's own encoder under test.
    Returns the ids checked. Raises `AssertionError` naming the operation and the arguments."""
    tools = [t for t in await server.list_tools() if isinstance(t, FunctionTool)]
    checked: list[str] = []
    for op in (o for o in operations(tools) if o.get):
        for args in [*_samples(op.args), *(examples or {}).get(op.id, [])]:
            canonical = encode(args)
            _require(len(canonical) <= MAX_QUERY, f"{op.id}: {args} is {len(canonical)} characters, over the {MAX_QUERY} a GET takes")
            _require(_decoded(op.id, canonical, op.args) == args, f"{op.id}: decode of {canonical!r} is not {args}")
            for order in _orders(list(args)):
                other = encode({k: args[k] for k in order})
                _require(other == canonical, f"{op.id}: argument order changed the URL, {canonical!r} became {other!r}")
        checked.append(op.id)
    return checked


def _require(ok: bool, message: str) -> None:  # noqa: FBT001 - a one-line guard, not an API
    if not ok:
        raise AssertionError(message)


def _decoded(op_id: str, query: str, schema: Mapping[str, Any]) -> Args:  # Any: a JSON Schema
    try:
        return decode_query(query, schema)
    except (KeyError, ValueError, StopIteration) as exc:
        msg = f"{op_id}: decode of {query!r} fails: {exc!r}"
        raise AssertionError(msg) from exc


def _orders(keys: list[str]) -> list[tuple[str, ...]]:
    """Every order of up to five names; more get the reverse and each rotation."""
    if len(keys) <= 5:
        return list(itertools.permutations(keys))
    return [tuple(keys[i:] + keys[:i]) for i in range(len(keys))] + [tuple(reversed(keys))]


def _branch(prop: Mapping[str, Any]) -> Mapping[str, Any]:  # Any: a JSON Schema
    return next(b for b in prop.get("anyOf", [prop]) if b != {"type": "null"})


def _text(value: Any) -> str:  # Any: a JSON scalar
    return str(value).lower() if isinstance(value, bool) else str(value)


def _read(text: str, prop: Mapping[str, Any]) -> Any:  # Any: a JSON scalar
    branch = _branch(prop)
    if "enum" in branch or "const" in branch:
        return next(m for m in branch.get("enum", [branch.get("const")]) if _text(m) == text)
    match branch.get("type"):
        case "integer":
            return int(text)
        case "number":
            return float(text)
        case "boolean":
            return {"true": True, "false": False}[text]
        case _:
            return text


def _samples(schema: Mapping[str, Any]) -> list[Args]:  # Any: a JSON Schema
    """Three argument sets: every parameter with awkward values, every parameter with edge values, the required ones alone."""
    props = schema.get("properties", {})
    awkward = {n: _value(p, first=True) for n, p in props.items()}
    edge = {n: _value(p, first=False) for n, p in props.items()}
    return [awkward, edge, {n: awkward[n] for n in schema.get("required", [])}]


def _value(prop: Mapping[str, Any], *, first: bool) -> Any:  # Any: a JSON scalar
    branch = _branch(prop)
    if "enum" in branch or "const" in branch:
        members = branch.get("enum", [branch.get("const")])
        return members[0 if first else -1]
    pair: tuple[Any, Any] = {"integer": (7, -3), "number": (1.5, -2.25), "boolean": (True, False)}.get(
        str(branch.get("type")), ("a b&c=d/é?+%#", "")
    )
    return pair[0 if first else 1]
