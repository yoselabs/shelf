"""The browser-page guard: which Host, Origin and Sec-Fetch-Site it lets through (moved from a2kay's transport tests)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest
from asgi_gate import BrowserGuard

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, MutableMapping

    from asgi_gate import Receive, Scope, Send

_LINK_PATHS = ("/", "/ui", "/ui/")
_LINK_PREFIXES = ("/e/",)


async def _inner(scope: Scope, receive: Receive, send: Send) -> None:
    del scope, receive
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"inner"})


def _status(
    headers: dict[str, str],
    *,
    bound: str = "127.0.0.1",
    hosts: Iterable[str] = (),
    method: str = "POST",
    path: str = "/v1/entity_read",
    link_paths: Iterable[str] = _LINK_PATHS,
    link_prefixes: Iterable[str] = _LINK_PREFIXES,
    link_match: Callable[[str], bool] | None = None,
) -> int:
    sent: list[dict[str, object]] = []

    async def receive() -> MutableMapping[str, object]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: MutableMapping[str, object]) -> None:
        sent.append(dict(message))

    scope: Scope = {
        "type": "http",
        "scheme": "http",
        "method": method,
        "path": path,
        "server": (bound, 7842),
        "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
    }
    guard = BrowserGuard(_inner, hosts, link_paths=link_paths, link_prefixes=link_prefixes, link_match=link_match)
    asyncio.run(guard(scope, receive, send))
    status = sent[0]["status"]
    assert isinstance(status, int)
    return status


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({"host": "127.0.0.1:7842"}, 200),
        ({"host": "localhost:7842"}, 200),
        ({"host": "[::1]:7842"}, 200),
        ({"host": "127.0.0.1:7842", "origin": "http://127.0.0.1:7842", "sec-fetch-site": "same-origin"}, 200),
        ({"host": "127.0.0.1:7842", "sec-fetch-site": "none"}, 200),  # typed in the address bar
        ({"host": "evil.example:7842"}, 421),
        ({"host": "evil.example:7842", "origin": "http://evil.example:7842", "sec-fetch-site": "same-origin"}, 421),
        ({}, 421),
        ({"host": "127.0.0.1:7842", "origin": "http://evil.example"}, 403),
        ({"host": "127.0.0.1:7842", "origin": "null"}, 403),
        ({"host": "127.0.0.1:7842", "sec-fetch-site": "cross-site"}, 403),
        ({"host": "127.0.0.1:7842", "sec-fetch-site": "Cross-Site"}, 403),
    ],
)
def test_a_request_from_elsewhere_is_refused(headers: dict[str, str], status: int) -> None:
    assert _status(headers) == status


@pytest.mark.parametrize(
    ("host", "status"),
    [
        ("a2kay:8000", 200),  # a name the operator lists
        ("127.0.0.1:8000", 200),
        ("0.0.0.0:8000", 421),  # the wildcard bind is no name a caller reaches
        ("192.168.1.20:8000", 421),  # a LAN address the operator did not list
    ],
)
def test_a_wildcard_bind_answers_loopback_and_the_listed_names_only(host: str, status: int) -> None:
    assert _status({"host": host}, bound="0.0.0.0", hosts=("a2kay",)) == status  # a container's bind


def test_the_bound_address_is_a_name_a_caller_reaches() -> None:
    assert _status({"host": "192.168.1.20:7842"}, bound="192.168.1.20") == 200
    assert _status({"host": "192.168.1.21:7842"}, bound="192.168.1.20") == 421


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        # behind a TLS proxy the server sees http, the browser's module script sends its page's https origin
        ({"host": "app.example", "origin": "https://app.example", "sec-fetch-site": "same-origin"}, 200),
        ({"host": "app.example", "origin": "http://app.example", "sec-fetch-site": "same-origin"}, 200),
        ({"host": "app.example", "origin": "https://evil.example"}, 403),
        ({"host": "app.example", "origin": "https://app.example.evil.example"}, 403),
        ({"host": "app.example", "origin": "https://app.example:8443"}, 403),
        ({"host": "evil.example", "origin": "https://evil.example"}, 421),  # an unlisted name stays refused
    ],
)
def test_a_listed_names_https_origin_is_its_own_behind_a_tls_proxy(headers: dict[str, str], status: int) -> None:
    assert _status(headers, bound="0.0.0.0", hosts=("app.example",), method="GET", path="/app.js") == status


def test_a_lifespan_passes_through() -> None:
    seen: list[str] = []

    async def inner(scope: Scope, receive: Receive, send: Send) -> None:
        del receive, send
        seen.append(str(scope["type"]))

    async def nothing() -> dict[str, object]:
        return {}

    async def ignore(message: object) -> None:
        del message

    asyncio.run(BrowserGuard(inner)({"type": "lifespan"}, nothing, ignore))
    assert seen == ["lifespan"]


_NAVIGATE = {"host": "127.0.0.1:7842", "sec-fetch-site": "cross-site", "sec-fetch-mode": "navigate"}


@pytest.mark.parametrize(
    ("method", "path", "headers", "status"),
    [
        # a link clicked on another site opens the configured pages
        ("GET", "/e/doc/q3-notes", _NAVIGATE, 200),
        ("HEAD", "/e/doc/q3-notes", _NAVIGATE, 200),
        ("GET", "/ui/", _NAVIGATE, 200),
        ("GET", "/ui", _NAVIGATE, 200),
        ("GET", "/", _NAVIGATE, 200),
        # and nothing else
        ("GET", "/v1/entity_read", _NAVIGATE, 403),
        ("GET", "/mcp", _NAVIGATE, 403),
        ("GET", "/healthz", _NAVIGATE, 403),
        ("GET", "/ui/app.js", _NAVIGATE, 403),
        # only a navigation: a script's fetch or an image from another site is refused
        ("GET", "/e/doc/q3-notes", {**_NAVIGATE, "sec-fetch-mode": "cors"}, 403),
        ("GET", "/e/doc/q3-notes", {**_NAVIGATE, "sec-fetch-mode": "no-cors"}, 403),
        ("GET", "/e/doc/q3-notes", {"host": "127.0.0.1:7842", "sec-fetch-site": "cross-site"}, 403),
        ("POST", "/e/doc/q3-notes", _NAVIGATE, 403),
        ("GET", "/e/doc/q3-notes", {**_NAVIGATE, "origin": "http://evil.example"}, 403),
        # the Host rule holds for a navigation too
        ("GET", "/e/doc/q3-notes", {**_NAVIGATE, "host": "evil.example:7842"}, 421),
    ],
)
def test_a_cross_site_click_reaches_the_configured_pages_only(method: str, path: str, headers: dict[str, str], status: int) -> None:
    assert _status(headers, method=method, path=path) == status


def test_with_no_link_pages_configured_every_cross_site_request_is_refused() -> None:
    assert _status(_NAVIGATE, method="GET", path="/", link_paths=(), link_prefixes=()) == 403


def _is_route(path: str) -> bool:
    """A single-page app's routes: what has no file extension under ``/ui/``."""
    return path.startswith("/ui/") and "." not in path.rpartition("/")[2]


@pytest.mark.parametrize(
    ("path", "status"),
    [("/ui/kit", 200), ("/ui/k/doc", 200), ("/ui/app.js", 403), ("/v1/entity_read", 403)],
)
def test_a_link_match_predicate_admits_the_routes_it_accepts_and_no_others(path: str, status: int) -> None:
    assert _status(_NAVIGATE, method="GET", path=path, link_paths=(), link_prefixes=(), link_match=_is_route) == status


def test_a_link_match_never_lets_through_a_cross_site_post_or_a_fetch() -> None:
    only_match = {"link_paths": (), "link_prefixes": (), "link_match": _is_route}
    post = _status(_NAVIGATE, method="POST", path="/ui/kit", **only_match)
    fetch = _status({**_NAVIGATE, "sec-fetch-mode": "cors"}, method="GET", path="/ui/kit", **only_match)
    assert (post, fetch) == (403, 403)
