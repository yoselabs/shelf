"""The operations of a built server: one per tool, or per `typing.get_overloads` overload of its function."""

from __future__ import annotations

import copy
import inspect
import typing
from dataclasses import dataclass
from typing import TYPE_CHECKING

from verbs._declare import GROUP_TAG, NOCACHE_TAG
from verbs._jsondoc import obj, seq

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastmcp.tools import FunctionTool

    from verbs._jsondoc import JsonObject

_SCALARS = frozenset({"string", "integer", "number", "boolean"})


@dataclass(frozen=True, slots=True)
class Operation:
    id: str
    tool: str
    args: JsonObject
    returns: object  # a type annotation, whatever the author wrote
    description: str
    get: bool  # a read-only tool whose every parameter is a flat scalar: a cacheable GET
    group: str | None = None  # the tool's `group:` tag: the OpenAPI tag that groups it in the docs and in generated clients
    cache: bool = True  # false: its reply changes without a write, so no ETag and no 304


def operations(tools: list[FunctionTool]) -> list[Operation]:
    """Every operation, tools in name order, overloads in declaration order (`name`, `name_2`, `name_3`)."""
    found: list[Operation] = []
    for tool in sorted(tools, key=lambda t: t.name):
        fn: Callable[..., object] = getattr(tool.fn, "__func__", tool.fn)
        read_only = bool(tool.annotations and tool.annotations.readOnlyHint)
        variants = typing.get_overloads(fn) or [fn]
        for index, variant in enumerate(variants):
            args = _narrow(tool.parameters, variant) if variant is not fn else copy.deepcopy(tool.parameters)
            hints = typing.get_type_hints(variant, include_extras=True)
            if "return" not in hints:
                msg = f"tool {tool.name!r} has no return annotation: an operation's reply is typed"
                raise TypeError(msg)
            op_id = tool.name if index == 0 else f"{tool.name}_{index + 1}"
            group = next((t.removeprefix(GROUP_TAG) for t in sorted(tool.tags) if t.startswith(GROUP_TAG)), None)
            cache = NOCACHE_TAG not in tool.tags
            found.append(
                Operation(
                    op_id, tool.name, args, _returns(hints["return"]), inspect.getdoc(fn) or "", read_only and _flat(args), group, cache
                )
            )
    return found


def _returns(hint: object) -> object:
    """The type a surface without exit codes replies with: `Reply[T]` is `T`."""
    from verbs._reply import Reply  # noqa: PLC0415

    return typing.get_args(hint)[0] if typing.get_origin(hint) is Reply else hint


def _narrow(schema: JsonObject, overload: Callable[..., object]) -> JsonObject:
    """The tool's argument schema cut to what one overload takes: its parameters, required when it gives no default."""
    # The wire name of a parameter drops the trailing underscore a Python keyword forces (`type_` is `type` on the wire).
    params = {p.name.removesuffix("_"): p for p in inspect.signature(overload).parameters.values() if p.name != "self"}
    narrowed = copy.deepcopy(schema)
    props = {k: v for k, v in obj(narrowed.get("properties")).items() if k in params and params[k].annotation not in (None, "None")}
    required = sorted(k for k in props if params[k].default is inspect.Parameter.empty)
    for name in required:  # the overload takes a value there, never None
        branches = [b for b in seq(obj(props[name]).get("anyOf")) if b != {"type": "null"}]
        if len(branches) == 1:
            props[name] = {k: v for k, v in obj(props[name]).items() if k not in ("anyOf", "default")} | obj(branches[0])
    narrowed["properties"] = props
    narrowed["required"] = required
    return narrowed


def _flat(args: JsonObject) -> bool:
    """Flat scalars only: JSON in a query string loses its TypeScript type (design note, section 3)."""
    return all(_scalar(p) for p in obj(args.get("properties")).values())


def _scalar(prop: object) -> bool:
    node = obj(prop)
    branches = [obj(b) for b in (seq(node["anyOf"]) if "anyOf" in node else [node]) if b != {"type": "null"}]
    return len(branches) == 1 and (branches[0].get("type") in _SCALARS or "enum" in branches[0] or "const" in branches[0])
