from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import socket
import sys
from typing import TYPE_CHECKING

from async_scope.cleanup import cleanup

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Awaitable, Callable

    import uvicorn

LOOPBACK = "127.0.0.1"


class ServeError(RuntimeError):
    pass


def _family(host: str) -> socket.AddressFamily:
    try:
        return socket.AF_INET6 if ipaddress.ip_address(host).version == 6 else socket.AF_INET
    except ValueError:
        return socket.AF_INET


def bind_loopback(host: str = LOOPBACK, port: int = 0, *, backlog: int = 16) -> socket.socket:
    sock = socket.socket(_family(host), socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((host, port))
    except OSError as exc:
        sock.close()
        msg = f"cannot bind TCP at {host}:{port}: {exc}"
        raise ServeError(msg) from exc
    sock.listen(backlog)
    return sock


@contextlib.asynccontextmanager
async def serve_asgi(
    app: Callable[..., Awaitable[None]],
    *,
    host: str = LOOPBACK,
    port: int = 0,
    startup_timeout: float = 10.0,
    shutdown_grace: float = 2.0,
    log_level: str = "warning",
) -> AsyncGenerator[str]:
    import uvicorn  # noqa: PLC0415

    _reset_sse_starlette_shutdown_flag()

    sock = bind_loopback(host, port)
    bound_port = int(sock.getsockname()[1])
    server = uvicorn.Server(uvicorn.Config(app, log_level=log_level, lifespan="on", timeout_graceful_shutdown=int(shutdown_grace / 2)))
    task = asyncio.create_task(_serve_without_exiting(server, sock))
    try:
        await _await_started(server, task, within=startup_timeout)
        yield f"http://{_authority(host, bound_port)}"
    finally:
        await cleanup(lambda: _stop(server, task, grace=shutdown_grace), sock.close, within=shutdown_grace + 10.0)


def _authority(host: str, port: int) -> str:
    return f"[{host}]:{port}" if _family(host) == socket.AF_INET6 else f"{host}:{port}"


async def _serve_without_exiting(server: uvicorn.Server, sock: socket.socket) -> None:
    try:
        await server.serve(sockets=[sock])
    except SystemExit as exc:
        msg = f"the server exited during startup (status {exc.code})"
        raise ServeError(msg) from exc


def _reset_sse_starlette_shutdown_flag() -> None:
    module = sys.modules.get("sse_starlette.sse")
    status = getattr(module, "AppStatus", None)
    if status is not None:
        status.should_exit = False


async def _await_started(server: uvicorn.Server, task: asyncio.Task[None], *, within: float) -> None:
    deadline = asyncio.get_running_loop().time() + within
    while not server.started:
        if task.done():
            task.result()
            msg = "the server exited during startup"
            raise ServeError(msg)
        if asyncio.get_running_loop().time() >= deadline:
            msg = f"the server did not start within {within}s"
            raise ServeError(msg)
        await asyncio.sleep(0.02)


async def _stop(server: uvicorn.Server, task: asyncio.Task[None], *, grace: float) -> None:
    server.should_exit = True
    try:
        await asyncio.wait_for(asyncio.shield(task), timeout=grace)
    except TimeoutError:
        task.cancel()
        await asyncio.wait([task])
        if not task.cancelled() and (failure := task.exception()) is not None:
            raise failure from None


__all__ = ["LOOPBACK", "ServeError", "bind_loopback", "serve_asgi"]
