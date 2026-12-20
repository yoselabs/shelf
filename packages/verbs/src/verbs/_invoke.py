"""Call a verb's function, whichever kind it is."""

from __future__ import annotations

import asyncio
import functools
import inspect
from typing import TYPE_CHECKING, cast

from verbs._reply import unwrap
from verbs._surface import in_surface

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping


async def invoke(fn: Callable[..., object], kwargs: Mapping[str, object]) -> object:
    """Call a tool function, whichever kind: a coroutine is awaited, a plain function runs in a thread; a `Reply` is its value."""
    if inspect.iscoroutinefunction(getattr(fn, "__func__", fn)):
        return unwrap(await cast("Awaitable[object]", fn(**kwargs)))
    result = await asyncio.to_thread(fn, **kwargs)
    return unwrap(await result if inspect.isawaitable(result) else result)


def tagged(fn: Callable[..., object], surface: str) -> Callable[..., object]:
    """`fn` that runs as `surface`, so `verbs.surface()` answers inside the verb."""

    @functools.wraps(fn)
    async def _run(**kwargs: object) -> object:
        with in_surface(surface):
            return await invoke(fn, kwargs)

    setattr(_run, "__signature__", inspect.signature(fn))  # noqa: B010 - PEP 362's introspection target, read by FastMCP
    return _run
