from __future__ import annotations

import functools
import inspect
import threading
import types
import typing
import weakref
from typing import TYPE_CHECKING

from fastmcp.server.dependencies import transform_context_annotations
from fastmcp.tools import FunctionTool

if TYPE_CHECKING:
    from collections.abc import Callable

    from verbs._declare import Declared


def _function_metadata(source: types.FunctionType) -> tuple[object, ...]:
    chain: list[object] = []
    seen: set[int] = set()
    while id(source) not in seen:
        seen.add(id(source))
        chain.append(
            (
                id(source),
                source.__name__,
                source.__qualname__,
                source.__doc__,
                tuple((name, id(value)) for name, value in source.__annotations__.items()),
                id(source.__defaults__),
                id(source.__kwdefaults__),
                id(getattr(source, "__signature__", None)),
            )
        )
        wrapped = getattr(source, "__wrapped__", None)
        if not isinstance(wrapped, types.FunctionType):
            break
        source = wrapped
    return tuple(chain)


def _fresh_callable(fn: Callable[..., object]) -> Callable[..., object]:
    source = fn.__func__ if isinstance(fn, types.MethodType) else fn
    if not isinstance(source, types.FunctionType):
        return fn
    fresh = types.FunctionType(source.__code__, source.__globals__, source.__name__, source.__defaults__, source.__closure__)
    functools.update_wrapper(fresh, source)
    fresh.__dict__.pop("__wrapped__")
    fresh.__dict__.update(source.__dict__)
    fresh.__annotations__ = source.__annotations__.copy()
    fresh.__kwdefaults__ = source.__kwdefaults__
    return types.MethodType(fresh, fn.__self__) if isinstance(fn, types.MethodType) else fresh


def _schema_placeholder() -> None:
    return None


def _schema_callable(fn: Callable[..., object]) -> Callable[..., object]:
    source = fn.__func__ if isinstance(fn, types.MethodType) else fn
    if not isinstance(source, types.FunctionType):
        return fn
    fresh = types.FunctionType(_schema_placeholder.__code__, source.__globals__, source.__name__)
    functools.update_wrapper(fresh, source)
    fresh.__dict__.pop("__wrapped__")
    fresh.__dict__.update({name: value for name, value in source.__dict__.items() if name != "__wrapped__"})
    fresh.__dict__.pop("_verbs_unbound", None)
    fresh.__dict__["__signature__"] = inspect.signature(fn)
    fresh.__annotations__ = typing.get_type_hints(fn, include_extras=True)
    return fresh


def _declared_function_tool(fn: Callable[..., object], declared: Declared, tags: set[str]) -> FunctionTool:
    return FunctionTool.from_function(
        fn,
        name=declared.name,
        title=declared.title,
        description=declared.description,
        tags=tags,
        annotations=declared.annotations(),
    )


class _FunctionTools:
    def __init__(self) -> None:
        self._templates: weakref.WeakKeyDictionary[types.FunctionType, dict[tuple[object, ...], FunctionTool]] = weakref.WeakKeyDictionary()
        self._lock = threading.RLock()

    def build(self, fn: Callable[..., object], declared: Declared, tags: set[str]) -> FunctionTool:
        source = fn.__func__ if isinstance(fn, types.MethodType) else fn
        if not isinstance(source, types.FunctionType):
            return _declared_function_tool(fn, declared, tags)
        key = (declared, frozenset(tags), isinstance(fn, types.MethodType), _function_metadata(source))
        fresh = _fresh_callable(fn)
        with self._lock:
            templates = self._templates.setdefault(source, {})
            template = templates.get(key)
            if template is None:
                schema_fn = _schema_callable(fn)
                tool = _declared_function_tool(schema_fn, declared, tags)
                if tool.fn is not schema_fn:
                    return _declared_function_tool(fresh, declared, tags)
                template = tool.model_copy(deep=True, update={"fn": _schema_placeholder, "return_type": None})
                templates[key] = template
            fresh = transform_context_annotations(fresh)
            result_type = typing.get_type_hints(fresh, include_extras=True).get("return", inspect.Signature.empty)
            return template.model_copy(deep=True, update={"fn": fresh, "return_type": result_type})


function_tools = _FunctionTools()
