from __future__ import annotations

import copy
import functools
import inspect
import typing
from typing import TYPE_CHECKING

from verbs._invoke import invoke
from verbs._surface import Only

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastmcp.tools import Tool


def without(fn: Callable[..., object], names: tuple[str, ...], *, what: str) -> Callable[..., object]:
    sig = inspect.signature(fn)
    for name in names:
        param = sig.parameters.get(name)
        if param is None or param.default is inspect.Parameter.empty:
            msg = f"{what}: cannot drop {name!r}; only a parameter with a default can be dropped (it takes {', '.join(sig.parameters)})"
            raise ValueError(msg)

    @functools.wraps(fn)
    async def _without(**kwargs: object) -> object:
        return await invoke(fn, kwargs)

    kept = [p for n, p in sig.parameters.items() if n not in names]
    setattr(_without, "__signature__", sig.replace(parameters=kept))  # noqa: B010
    return _without


def only_names(fn: Callable[..., object], surface: str) -> tuple[str, ...]:
    try:
        hints = typing.get_type_hints(fn, include_extras=True)
    except (NameError, TypeError):
        return ()
    return tuple(
        name
        for name, hint in hints.items()
        if any(isinstance(m, Only) and surface not in m.surfaces for m in getattr(hint, "__metadata__", ()))
    )


def drop_params(tool: Tool, *names: str) -> Tool:
    from fastmcp.tools import FunctionTool  # noqa: PLC0415

    if not isinstance(tool, FunctionTool):
        msg = f"{tool.name}: only a function tool has parameters to drop"
        raise TypeError(msg)
    rebuilt = FunctionTool.from_function(
        without(tool.fn, names, what=tool.name),
        name=tool.name,
        title=tool.title,
        description=tool.description,
        tags=tool.tags,
        annotations=tool.annotations,
        meta=tool.meta,
        output_schema=None,
    )
    schema = copy.deepcopy(tool.parameters)
    for name in names:
        schema.get("properties", {}).pop(name, None)
    if "required" in schema:
        schema["required"] = [r for r in schema["required"] if r not in names]
    return rebuilt.model_copy(update={"parameters": schema})
