"""Call a verb's function, whichever kind it is."""

from __future__ import annotations

import asyncio
import inspect
from typing import TYPE_CHECKING, Any

from verbs._reply import unwrap

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping


async def invoke(fn: Callable[..., Any], kwargs: Mapping[str, Any]) -> Any:  # Any: any tool function
    """Call a tool function, whichever kind: a coroutine is awaited, a plain function runs in a thread; a `Reply` is its value."""
    if inspect.iscoroutinefunction(getattr(fn, "__func__", fn)):
        return unwrap(await fn(**kwargs))
    result = await asyncio.to_thread(fn, **kwargs)
    return unwrap(await result if inspect.isawaitable(result) else result)
