"""Call a verb's function, whichever kind it is."""

from __future__ import annotations

import asyncio
import inspect
from typing import TYPE_CHECKING, cast

from verbs._reply import unwrap

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping


async def invoke(fn: Callable[..., object], kwargs: Mapping[str, object]) -> object:
    """Call a tool function, whichever kind: a coroutine is awaited, a plain function runs in a thread; a `Reply` is its value."""
    if inspect.iscoroutinefunction(getattr(fn, "__func__", fn)):
        return unwrap(await cast("Awaitable[object]", fn(**kwargs)))
    result = await asyncio.to_thread(fn, **kwargs)
    return unwrap(await result if inspect.isawaitable(result) else result)
