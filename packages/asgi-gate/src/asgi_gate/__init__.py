"""ASGI gates in front of an app: a header token, the Host the request was addressed to, or a page from elsewhere.

Two ways to know a token sit behind the one gate:

- :class:`StaticTokenGate` — a static secret, compared in constant time; :func:`stable_token`
  mints it once to a ``0600`` file and reuses it, so a client recipe survives a restart.
- :class:`LeaseTokenGate` — a :class:`LeaseSet` of minted tokens, resolved on every request:
  no TTL, and a revoke fails the very next call.

- :class:`HostGate` — only a request addressed to an allowed ``Host`` (port included) is
  answered, which stops DNS rebinding on a loopback server; :func:`local_hosts` builds the set.

- :class:`BrowserGuard` — the whole browser-page rule for a server on a port a browser can reach: a
  Host that is no name of this server (``421``), an Origin that is not its own (``403``) and a
  ``Sec-Fetch-Site: cross-site`` request (``403``, except a top-level ``GET`` navigation to configured pages).

- :class:`ResponseOnceMiddleware` — a request is answered once: the second response an MCP SDK sends after its
  ``202`` already went out (and the closed-stream error after it) is dropped instead of logged as a traceback.

Missing or refused token → ``401``, refused host → ``403``, each with a JSON body. Non-HTTP scopes (``lifespan``,
``websocket``) pass straight through so the wrapped app's own lifecycle still runs.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import Awaitable, Callable, Iterable, MutableMapping
from fnmatch import fnmatchcase
from ipaddress import IPv4Address, IPv6Address, ip_address
from typing import TYPE_CHECKING, Generic, Protocol, TypeVar, cast
from urllib.parse import SplitResult, urlsplit

if TYPE_CHECKING:
    from pathlib import Path

Scope = MutableMapping[str, object]
Receive = Callable[[], Awaitable[MutableMapping[str, object]]]
Send = Callable[[MutableMapping[str, object]], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

_P = TypeVar("_P")
_TOKEN_BYTES = 32


async def _reply(send: Send, status: int, body: bytes) -> None:
    await send({"type": "http.response.start", "status": status, "headers": [(b"content-type", b"application/json")]})
    await send({"type": "http.response.body", "body": body})


class TokenGate:
    """ASGI middleware: pass an HTTP request only when its ``header`` token ``accepts``."""

    def __init__(
        self, app: ASGIApp, *, header: str, accepts: Callable[[str], bool], deny_message: str = "missing or invalid token"
    ) -> None:
        self._app = app
        self._header = header.lower().encode()
        self._accepts = accepts
        self._deny_body = json.dumps({"error": deny_message}).encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        token = self._token(scope)
        if token is None or not self._accepts(token):
            await self._deny(send)
            return
        await self._app(scope, receive, send)

    def _token(self, scope: Scope) -> str | None:
        raw_headers = cast("Iterable[tuple[bytes, bytes]]", scope.get("headers") or ())
        raw = dict(raw_headers).get(self._header)
        if not isinstance(raw, bytes):
            return None
        try:
            return raw.decode()
        except UnicodeDecodeError:
            return None

    async def _deny(self, send: Send) -> None:
        await _reply(send, 401, self._deny_body)


class StaticTokenGate(TokenGate):
    """A :class:`TokenGate` over one static secret, compared in constant time."""

    def __init__(self, app: ASGIApp, token: str, *, header: str, deny_message: str = "missing or invalid token") -> None:
        if not token:
            msg = "a static token gate needs a non-empty token"
            raise ValueError(msg)
        super().__init__(app, header=header, accepts=lambda given: secrets.compare_digest(given, token), deny_message=deny_message)


class LeaseSet(Generic[_P]):
    """An in-memory ``token -> holder`` set with mint / revoke / resolve. Never serialized."""

    def __init__(self) -> None:
        self._leases: dict[str, _P] = {}

    def mint(self, holder: _P) -> str:
        """A fresh unguessable token (``secrets.token_urlsafe(32)``) that resolves to ``holder``."""
        token = secrets.token_urlsafe(_TOKEN_BYTES)
        self._leases[token] = holder
        return token

    def revoke(self, token: str) -> None:
        """Drop ``token`` (idempotent). Effective on the next request."""
        self._leases.pop(token, None)

    def resolve(self, token: str) -> _P | None:
        """The holder of ``token``, or ``None`` when unknown or revoked.

        A constant-time scan, not ``dict.get``: a dict lookup short-circuits on the first
        differing byte, so its timing leaks a prefix. The set is small (one per live lease).
        """
        found: _P | None = None
        for known, holder in self._leases.items():
            if secrets.compare_digest(known, token):
                found = holder
        return found

    def __len__(self) -> int:
        return len(self._leases)


class Resolver(Protocol):
    """Anything that resolves a token to its holder, ``None`` when it is not live: a :class:`LeaseSet`."""

    def resolve(self, token: str, /) -> object | None: ...


class LeaseTokenGate(TokenGate):
    """A :class:`TokenGate` that passes a token only while ``leases`` resolves it."""

    def __init__(self, app: ASGIApp, leases: Resolver, *, header: str, deny_message: str = "missing or invalid lease token") -> None:
        super().__init__(app, header=header, accepts=lambda given: leases.resolve(given) is not None, deny_message=deny_message)


class HostGate:
    """ASGI middleware: pass an HTTP request only when its ``Host`` header is one of ``hosts`` (whole, port included).

    A missing ``Host`` is refused. Refusal is ``403`` with ``{"error": <deny_message>}``. Non-HTTP scopes pass through.
    """

    def __init__(self, app: ASGIApp, hosts: Iterable[str], *, deny_message: str = "forbidden_host") -> None:
        self._app = app
        self._hosts = frozenset(hosts)
        self._deny_body = json.dumps({"error": deny_message}).encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        raw_headers = cast("Iterable[tuple[bytes, bytes]]", scope.get("headers") or ())
        raw = dict(raw_headers).get(b"host")
        if not isinstance(raw, bytes) or raw.decode("latin-1") not in self._hosts:
            await _reply(send, 403, self._deny_body)
            return
        await self._app(scope, receive, send)


_LOOPBACK_NAMES = ("127.0.0.1", "localhost", "::1")
_LINK_METHODS = frozenset({"GET", "HEAD"})
_DEFAULT_PORTS = {"http": 80, "https": 443}


class BrowserGuard:
    """ASGI middleware refusing a request that comes from a web page elsewhere; non-HTTP scopes pass through.

    - ``Host`` must be loopback, the address the server is bound to (``scope["server"]``, never a
      wildcard) or match a name in ``allowed_hosts`` (``fnmatch`` patterns, port ignored); else ``421``.
    - ``Origin``, when a browser sends one, must be the request's own origin, loopback to loopback, or
      ``https://`` plus a name in ``allowed_hosts`` (the page behind a TLS proxy: the server sees ``http``,
      the browser sends its page's ``https`` origin); else ``403``.
    - ``Sec-Fetch-Site: cross-site`` is refused, ``403``: a page on another site cannot even make the call
      it cannot read the reply of. Exception: a ``GET``/``HEAD`` with ``Sec-Fetch-Mode: navigate`` (a
      click on a link) to a path in ``link_paths``, under a prefix in ``link_prefixes``, or one that
      ``link_match(path)`` accepts (for a route set no prefix can say, such as a single-page app's routes
      but not its files). The Host rule still holds for it.

    A caller that is not a browser sends whatever headers it likes: this stops pages, not programs; who may
    reach the port at all is the bind and the network in front of it.
    """

    def __init__(
        self,
        app: ASGIApp,
        allowed_hosts: Iterable[str] = (),
        *,
        link_paths: Iterable[str] = (),
        link_prefixes: Iterable[str] = (),
        link_match: Callable[[str], bool] | None = None,
    ) -> None:
        self._app = app
        self._hosts = tuple(allowed_hosts)
        self._origins = tuple(f"https://{name}" for name in self._hosts)
        self._link_paths = frozenset(link_paths)
        self._link_prefixes = tuple(link_prefixes)
        self._link_match = link_match

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        headers = _headers(scope)
        if headers.get("sec-fetch-site", "").strip().lower() == "cross-site" and not self._link_click(scope, headers):
            await _text(send, 403, b"Forbidden cross-site request")
            return
        host = headers.get("host", "")
        if not any(fnmatchcase(_host_name(host), _host_name(allowed)) for allowed in self._allowed_hosts(scope)):
            await _text(send, 421, b"Misdirected Request")
            return
        origin = headers.get("origin")
        if origin and not self._origin_allowed(origin, f"{scope.get('scheme', 'http')}://{host}", host):
            await _text(send, 403, b"Forbidden Origin")
            return
        await self._app(scope, receive, send)

    def _allowed_hosts(self, scope: Scope) -> tuple[str, ...]:
        bound = cast("tuple[str, int] | None", scope.get("server"))
        names = [*_LOOPBACK_NAMES, *self._hosts]
        if bound and not _is_unspecified(bound[0]):
            names.append(bound[0])
        return tuple(names)

    def _origin_allowed(self, origin: str, request_origin: str, host: str) -> bool:
        normalized = _normalize_origin(origin)
        if any(fnmatchcase(normalized, _normalize_origin(allowed)) for allowed in self._origins):
            return True
        if _is_loopback(_origin_host(origin)) and _is_loopback(host):
            return True
        return normalized == _normalize_origin(request_origin)

    def _link_click(self, scope: Scope, headers: dict[str, str]) -> bool:
        """A top-level ``GET``/``HEAD`` navigation to a configured page: what a link click sends, never a script's fetch."""
        path = str(scope.get("path", ""))
        return (
            scope.get("method") in _LINK_METHODS
            and headers.get("sec-fetch-mode", "").strip().lower() == "navigate"
            and (path in self._link_paths or path.startswith(self._link_prefixes) or self._matches(path))
        )

    def _matches(self, path: str) -> bool:
        return self._link_match is not None and self._link_match(path)


def _headers(scope: Scope) -> dict[str, str]:
    raw = cast("Iterable[tuple[bytes, bytes]]", scope.get("headers") or ())
    return {name.decode("latin-1").lower(): value.decode("latin-1") for name, value in raw}


async def _text(send: Send, status: int, body: bytes) -> None:
    headers = [(b"content-type", b"text/plain; charset=utf-8"), (b"content-length", str(len(body)).encode())]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


def _host_name(host: str) -> str:
    """The name in a ``Host`` value, lower-cased, without its port or brackets."""
    host = host.strip().lower()
    if host.startswith("["):
        end = host.find("]")
        return host[1:end] if end != -1 else host
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


def _ip(name: str) -> IPv4Address | IPv6Address | None:
    try:
        return ip_address(name)
    except ValueError:
        return None


def _is_loopback(host: str) -> bool:
    name = _host_name(host)
    address = _ip(name)
    return name == "localhost" or (address is not None and address.is_loopback)


def _is_unspecified(host: str) -> bool:
    name = _host_name(host)
    address = _ip(name)
    return not name or (address is not None and address.is_unspecified)


def _split(origin: str) -> tuple[SplitResult, int | None] | None:
    """The parts of ``origin`` and its port; ``None`` when it does not parse."""
    try:
        parsed = urlsplit(origin)
        port = parsed.port
    except ValueError:
        return None
    return parsed, port


def _origin_host(origin: str) -> str:
    split = _split(origin)
    return (split[0].hostname or "") if split else ""


def _normalize_origin(origin: str) -> str:
    """``scheme://host:port`` with the scheme's default port spelled out, lower-cased; anything else, lower-cased as is."""
    origin = origin.strip().rstrip("/")
    split = _split(origin)
    if split is None:
        return origin.lower()
    parsed, port = split
    if not parsed.scheme or not parsed.hostname or parsed.path or parsed.query or parsed.fragment:
        return origin.lower()
    scheme = parsed.scheme.lower()
    name = _host_name(parsed.hostname)
    host = f"[{name}]" if ":" in name else name
    port = port or _DEFAULT_PORTS.get(scheme)
    return f"{scheme}://{host}" if port is None else f"{scheme}://{host}:{port}"


def local_hosts(host: IPv4Address | IPv6Address, port: int) -> frozenset[str]:
    """The ``Host`` values a client of a server bound to ``host:port`` sends: ``127.0.0.1``, ``localhost`` and the literal."""
    authority = f"[{host}]" if isinstance(host, IPv6Address) else str(host)
    return frozenset({f"127.0.0.1:{port}", f"localhost:{port}", f"{authority}:{port}"})


def stable_token(path: Path) -> str:
    """The token stored at ``path``; minted into a new ``0600`` file when there is none."""
    if path.exists():
        existing = path.read_text(encoding="utf-8").strip()
        if existing:
            return existing
    token = secrets.token_urlsafe(_TOKEN_BYTES)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o600, exist_ok=True)  # 0600 before the secret is written: never world-readable
    path.chmod(0o600)
    path.write_text(token, encoding="utf-8")
    return token


_STREAM_CLOSED = "ClosedResourceError"


class ResponseOnceMiddleware:
    """Answer an HTTP request once: swallow what the MCP SDK does after its reply went out.

    The SDK's streamable-HTTP transport answers a POST that carries a notification with ``202`` *first* and only then
    hands the message to the session's reader. When the session ends in between (a client that sends
    ``notifications/initialized`` and closes at once, as a health probe does), the hand-over raises
    ``ClosedResourceError``; the SDK catches it and sends a ``500`` on top of the reply already out, so the server logs
    ``Unexpected ASGI message 'http.response.start' sent, after response already completed`` with a traceback.

    The client already has its ``202``; nothing is wrong. This drops the second response, and the closed-stream error
    that follows it, only once the first response has gone out. A request with no response yet, and any other error,
    pass through untouched. Non-HTTP scopes pass through.
    """

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        started = False
        dropping = False

        async def once(message: MutableMapping[str, object]) -> None:
            nonlocal started, dropping
            if message["type"] == "http.response.start":
                if started:
                    dropping = True  # a second response: the first one is already out
                    return
                started = True
            elif dropping:
                return  # the body of the dropped second response
            await send(message)

        try:
            await self._app(scope, receive, once)
        except Exception as exc:
            if not (started and any(c.__name__ == _STREAM_CLOSED for c in type(exc).__mro__)):
                raise


__all__ = [
    "ASGIApp",
    "BrowserGuard",
    "HostGate",
    "LeaseSet",
    "LeaseTokenGate",
    "Receive",
    "Resolver",
    "ResponseOnceMiddleware",
    "Scope",
    "Send",
    "StaticTokenGate",
    "TokenGate",
    "local_hosts",
    "stable_token",
]
