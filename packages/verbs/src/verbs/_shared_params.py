from __future__ import annotations

import functools
import inspect
import typing
from dataclasses import is_dataclass
from typing import TYPE_CHECKING

from pydantic import TypeAdapter

from verbs._invoke import invoke
from verbs._jsondoc import obj
from verbs._registry import DeclarationError
from verbs._surface import in_shared

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastmcp.tools import FunctionTool


def with_shared(tool: FunctionTool, shared: object) -> FunctionTool:
    if not isinstance(shared, type):
        return tool.model_copy(update={"fn": _fixed(tool.fn, shared)})
    if not is_dataclass(shared):
        msg = f"shared must be a dataclass (or an instance of one), not {shared!r}"
        raise DeclarationError(msg)
    hints = typing.get_type_hints(shared, include_extras=True)
    own = inspect.signature(tool.fn).parameters
    fields = dict(inspect.signature(shared).parameters)
    clash = sorted(set(fields) & set(own))
    if clash:
        msg = f"{tool.name}: a parameter is named like a shared option ({', '.join(clash)}); rename one"
        raise DeclarationError(msg)
    props = obj(TypeAdapter(shared).json_schema().get("properties"))
    schema = {**tool.parameters, "properties": {**obj(tool.parameters.get("properties")), **props}}
    wrapped = _taking(tool.fn, shared, tuple(fields))
    added = [
        fields[name].replace(kind=inspect.Parameter.KEYWORD_ONLY, annotation=hints.get(name, fields[name].annotation)) for name in fields
    ]
    setattr(wrapped, "__signature__", inspect.signature(tool.fn).replace(parameters=[*own.values(), *added]))  # noqa: B010
    return tool.model_copy(update={"fn": wrapped, "parameters": schema})


def _fixed(fn: Callable[..., object], options: object) -> Callable[..., object]:
    @functools.wraps(fn)
    async def _fixed_options(**kwargs: object) -> object:
        with in_shared(options):
            return await invoke(fn, kwargs)

    setattr(_fixed_options, "__signature__", inspect.signature(fn))  # noqa: B010
    return _fixed_options


def _taking(fn: Callable[..., object], shared: type, names: tuple[str, ...]) -> Callable[..., object]:
    @functools.wraps(fn)
    async def _shared_options(**kwargs: object) -> object:
        options = shared(**{name: kwargs.pop(name) for name in names if name in kwargs})
        with in_shared(options):
            return await invoke(fn, kwargs)

    return _shared_options
