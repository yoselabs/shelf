from __future__ import annotations

import asyncio
import socket
from typing import TYPE_CHECKING

import httpx
import pytest
from async_scope.asgi import LOOPBACK, ServeError, bind_loopback, serve_asgi

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping

pytestmark = pytest.mark.net

Message = dict[str, object]


async def _ok_app(
    scope: Mapping[str, object], receive: Callable[[], Awaitable[Message]], send: Callable[[Message], Awaitable[None]]
) -> None:
    if scope["type"] == "lifespan":
        await _drain_lifespan(receive, send)
        return
    await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/plain")]})
    await send({"type": "http.response.body", "body": b"pong"})


async def _never_finishing_app(
    scope: Mapping[str, object], receive: Callable[[], Awaitable[Message]], send: Callable[[Message], Awaitable[None]]
) -> None:
    if scope["type"] == "lifespan":
        await _drain_lifespan(receive, send)
        return
    await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/plain")]})
    await send({"type": "http.response.body", "body": b"opening", "more_body": True})
    await asyncio.sleep(3600)


async def _drain_lifespan(receive: Callable[[], Awaitable[Message]], send: Callable[[Message], Awaitable[None]]) -> None:
    while True:
        message = await receive()
        if message["type"] == "lifespan.startup":
            await send({"type": "lifespan.startup.complete"})
        elif message["type"] == "lifespan.shutdown":
            await send({"type": "lifespan.shutdown.complete"})
            return


def test_bind_loopback_picks_a_free_port_and_reports_it() -> None:
    sock = bind_loopback()
    try:
        host, port = sock.getsockname()
        assert host == LOOPBACK
        assert port > 0
    finally:
        sock.close()


def test_bind_loopback_picks_a_different_port_each_time() -> None:
    first = bind_loopback()
    second = bind_loopback()
    try:
        assert first.getsockname()[1] != second.getsockname()[1]
    finally:
        first.close()
        second.close()


def test_bind_loopback_raises_serve_error_on_a_taken_port() -> None:
    held = bind_loopback()
    try:
        taken = int(held.getsockname()[1])
        with pytest.raises(ServeError, match="cannot bind TCP"):
            bind_loopback(port=taken)
    finally:
        held.close()


def test_bind_loopback_closes_the_socket_when_the_bind_fails() -> None:
    with pytest.raises(ServeError):
        bind_loopback(host="203.0.113.1")


async def test_serve_asgi_answers_a_real_request() -> None:
    async with serve_asgi(_ok_app) as url:
        async with httpx.AsyncClient() as client:
            response = await client.get(f"{url}/ping")
        assert response.status_code == 200
        assert response.text == "pong"


async def test_serve_asgi_yields_a_base_url_with_no_path_and_no_trailing_slash() -> None:
    async with serve_asgi(_ok_app) as url:
        assert url.startswith(f"http://{LOOPBACK}:")
        assert not url.endswith("/")
        assert int(url.rsplit(":", 1)[1]) > 0


async def test_serve_asgi_releases_the_port_on_exit() -> None:
    async with serve_asgi(_ok_app) as url:
        port = int(url.rsplit(":", 1)[1])

    reclaimed = bind_loopback(port=port)
    reclaimed.close()


async def test_a_failed_startup_raises_instead_of_exiting_the_process() -> None:

    async def exploding_app(scope: Mapping[str, object], receive: object, send: object) -> None:
        msg = "lifespan refused"
        raise RuntimeError(msg)

    with pytest.raises(ServeError, match="exited during startup"):
        async with serve_asgi(exploding_app, startup_timeout=5.0):
            pass


async def test_a_server_that_never_starts_gives_up_instead_of_spinning() -> None:
    async def silent_app(scope: Mapping[str, object], receive: object, send: object) -> None:
        await asyncio.sleep(3600)

    with pytest.raises(ServeError, match="did not start within"):
        async with serve_asgi(silent_app, startup_timeout=0.5):
            pass


async def test_a_second_serve_is_not_poisoned_by_the_first() -> None:
    from sse_starlette.sse import AppStatus  # noqa: PLC0415

    AppStatus.should_exit = True

    async with serve_asgi(_ok_app) as url:
        assert not AppStatus.should_exit
        async with httpx.AsyncClient() as client:
            assert (await client.get(f"{url}/ping")).text == "pong"


async def test_two_serves_in_one_process_both_answer() -> None:
    for _ in range(2):
        async with serve_asgi(_ok_app) as url, httpx.AsyncClient() as client:
            assert (await client.get(f"{url}/ping")).status_code == 200


async def test_teardown_does_not_wait_for_a_stream_that_never_ends() -> None:
    loop = asyncio.get_running_loop()

    async with serve_asgi(_never_finishing_app, shutdown_grace=1.0) as url:
        client = httpx.AsyncClient(timeout=30.0)
        request = client.build_request("GET", f"{url}/stream")
        response = await client.send(request, stream=True)
        assert response.status_code == 200
        entered = loop.time()

    assert loop.time() - entered < 2.0
    await client.aclose()


async def test_the_port_is_free_even_after_a_stream_held_it_open() -> None:
    async with serve_asgi(_never_finishing_app) as url:
        port = int(url.rsplit(":", 1)[1])
        client = httpx.AsyncClient(timeout=30.0)
        await client.send(client.build_request("GET", f"{url}/stream"), stream=True)

    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        probe.bind((LOOPBACK, port))
    finally:
        probe.close()
        await client.aclose()


def test_bind_loopback_binds_an_ipv6_literal_with_the_ipv6_family() -> None:
    try:
        sock = bind_loopback("::1")
    except ServeError:
        pytest.skip("no IPv6 loopback on this machine")
    with sock:
        assert sock.family == socket.AF_INET6
        assert sock.getsockname()[1] > 0


def test_bind_loopback_accepts_a_non_loopback_ipv4_wildcard() -> None:
    with bind_loopback("0.0.0.0") as sock:
        assert sock.family == socket.AF_INET


async def test_serve_asgi_brackets_an_ipv6_literal_in_the_base_url() -> None:
    try:
        probe = bind_loopback("::1")
    except ServeError:
        pytest.skip("no IPv6 loopback on this machine")
    probe.close()
    async with serve_asgi(_ok_app, host="::1") as url:
        assert url.startswith("http://[::1]:")
        async with httpx.AsyncClient() as client:
            assert (await client.get(url + "/")).text == "pong"
