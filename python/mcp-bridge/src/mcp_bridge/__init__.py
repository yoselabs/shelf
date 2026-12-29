from __future__ import annotations

import asyncio
import functools
from typing import TYPE_CHECKING, Self, override

import httpx
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.server.providers.proxy import FastMCPProxy, ProxyClient

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

DEFAULT_WAIT = 60.0
_RETRY = 0.5


def build_bridge(
    url: str,
    *,
    headers: Mapping[str, str] | Callable[[], Mapping[str, str]] | None = None,
    wait: float = DEFAULT_WAIT,
    name: str = "bridge",
) -> FastMCPProxy:

    def client() -> ProxyClient[StreamableHttpTransport]:
        sent = dict(headers() if callable(headers) else headers or {})
        return _waiting_client()(StreamableHttpTransport(url, headers=sent), wait=wait)

    return FastMCPProxy(client_factory=client, name=name)


def downstream_client_name() -> str | None:
    from fastmcp.server.dependencies import get_context  # noqa: PLC0415

    try:
        params = get_context().session.client_params
    except (RuntimeError, AttributeError):
        return None
    return params.clientInfo.name if params is not None and params.clientInfo.name else None


def refused(exc: BaseException) -> bool:
    found: BaseException | None = exc
    while found is not None:
        if isinstance(found, httpx.ConnectError):
            return True
        found = found.__cause__ or found.__context__
    return False


@functools.cache
def _waiting_client() -> type[ProxyClient[StreamableHttpTransport]]:
    class WaitingClient(ProxyClient):  # pyrefly: ignore[implicit-any-type-argument]
        def __init__(self, transport: StreamableHttpTransport, *, wait: float) -> None:
            super().__init__(transport)
            self._wait = wait

        @override
        async def __aenter__(self) -> Self:
            deadline = asyncio.get_running_loop().time() + self._wait
            while True:
                try:
                    await super().__aenter__()
                except Exception as exc:
                    if not refused(exc) or asyncio.get_running_loop().time() >= deadline:
                        raise
                    await asyncio.sleep(_RETRY)
                else:
                    return self

    return WaitingClient


__all__ = ["DEFAULT_WAIT", "build_bridge", "downstream_client_name", "refused"]
