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
    def __init__(self, app: ASGIApp, token: str, *, header: str, deny_message: str = "missing or invalid token") -> None:
        if not token:
            msg = "a static token gate needs a non-empty token"
            raise ValueError(msg)
        super().__init__(app, header=header, accepts=lambda given: secrets.compare_digest(given, token), deny_message=deny_message)


class LeaseSet(Generic[_P]):
    def __init__(self) -> None:
        self._leases: dict[str, _P] = {}

    def mint(self, holder: _P) -> str:
        token = secrets.token_urlsafe(_TOKEN_BYTES)
        self._leases[token] = holder
        return token

    def revoke(self, token: str) -> None:
        self._leases.pop(token, None)

    def resolve(self, token: str) -> _P | None:
        found: _P | None = None
        for known, holder in self._leases.items():
            if secrets.compare_digest(known, token):
                found = holder
        return found

    def __len__(self) -> int:
        return len(self._leases)


class Resolver(Protocol):
    def resolve(self, token: str, /) -> object | None: ...


class LeaseTokenGate(TokenGate):
    def __init__(self, app: ASGIApp, leases: Resolver, *, header: str, deny_message: str = "missing or invalid lease token") -> None:
        super().__init__(app, header=header, accepts=lambda given: leases.resolve(given) is not None, deny_message=deny_message)


class HostGate:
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
    authority = f"[{host}]" if isinstance(host, IPv6Address) else str(host)
    return frozenset({f"127.0.0.1:{port}", f"localhost:{port}", f"{authority}:{port}"})


def stable_token(path: Path) -> str:
    if path.exists():
        existing = path.read_text(encoding="utf-8").strip()
        if existing:
            return existing
    token = secrets.token_urlsafe(_TOKEN_BYTES)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o600, exist_ok=True)
    path.chmod(0o600)
    path.write_text(token, encoding="utf-8")
    return token


_STREAM_CLOSED = "ClosedResourceError"


class ResponseOnceMiddleware:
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
                    dropping = True
                    return
                started = True
            elif dropping:
                return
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
