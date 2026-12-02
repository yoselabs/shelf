"""Shaping a registered tool for one surface: drop a parameter so it is refused when sent."""

from __future__ import annotations

import functools
import inspect
import typing
from typing import TYPE_CHECKING, Any

from verbs._invoke import invoke
from verbs._surface import Only

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastmcp.tools import Tool


def without(fn: Callable[..., Any], names: tuple[str, ...], *, what: str) -> Callable[..., Any]:  # Any: any tool function
    """`fn` as a function that does not take `names` (each needs a default, since the call can no longer send it)."""
    sig = inspect.signature(fn)
    for name in names:
        param = sig.parameters.get(name)
        if param is None or param.default is inspect.Parameter.empty:
            msg = f"{what}: cannot drop {name!r}; only a parameter with a default can be dropped (it takes {', '.join(sig.parameters)})"
            raise ValueError(msg)

    @functools.wraps(fn)
    async def _without(**kwargs: Any) -> Any:  # Any: any tool function
        return await invoke(fn, kwargs)

    kept = [p for n, p in sig.parameters.items() if n not in names]
    setattr(_without, "__signature__", sig.replace(parameters=kept))  # noqa: B010 - PEP 362's introspection target
    return _without


def only_names(fn: Callable[..., Any], surface: str) -> tuple[str, ...]:  # Any: any tool function
    """The parameters of `fn` marked `verbs.Only(...)` for surfaces other than `surface`."""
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
    """`tool` without the parameters `names`: gone from its schema, and refused as an unknown argument when a call sends one.

    The tool is rebuilt from its function with a signature that lacks them, so the refusal does not rest on the schema alone.
    Only a parameter with a default can go: the function still runs without it.
    """
    from fastmcp.tools import FunctionTool  # noqa: PLC0415

    from verbs._schema import lean  # noqa: PLC0415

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
    return rebuilt.model_copy(update={"parameters": lean(rebuilt.parameters)})
