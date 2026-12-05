"""The single HTTP-GET primitive — curl_cffi with browser TLS impersonation.

`fetch_bytes` performs one GET via :class:`curl_cffi.requests.AsyncSession` with a
browser JA3/JA4 TLS fingerprint, optional proxy, optional cookies, conditional-GET
headers, and an optional injected circuit breaker. It never raises on a routine
failure (timeout, connection error, proxy error, non-2xx) — every outcome maps to a
:class:`FetchVerdict` on the returned :class:`FetchOutcome`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, NotRequired, cast

from curl_cffi import requests as cr
from curl_cffi.requests import exceptions as ce
from typing_extensions import TypedDict

from .models import FetchOutcome, FetchVerdict

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from contextlib import AbstractAsyncContextManager

    from curl_cffi.requests.session import ProxySpec


class _RequestOptions(TypedDict, closed=True):  # closed: an open TypedDict spread by `**` types every extra key as `object` (PEP 728)
    headers: dict[str, str]
    timeout: float
    allow_redirects: bool
    stream: bool
    proxies: NotRequired[ProxySpec]
    cookies: NotRequired[dict[str, str]]


_DEFAULT_IMPERSONATE = "chrome120"
_DEFAULT_TIMEOUT_S = 10.0
#: Default cap on a response body: 64 MiB. Generous for pages, feeds and PDFs; an unbounded body is what it stops.
DEFAULT_MAX_BODY_BYTES = 64 * 1024 * 1024


def conditional_headers(extras: dict[str, str] | None) -> dict[str, str]:
    """Translate cached ``etag`` / ``last_modified`` values into conditional-GET headers.

    Robust to missing, blank, or non-string values.
    """
    if not extras:
        return {}
    out: dict[str, str] = {}
    etag = extras.get("etag")
    if isinstance(etag, str) and etag:
        out["If-None-Match"] = etag
    last_modified = extras.get("last_modified")
    if isinstance(last_modified, str) and last_modified:
        out["If-Modified-Since"] = last_modified
    return out


def _is_proxy_error(exc: BaseException) -> bool:
    # curl_cffi surfaces proxy failures via a generic RequestException; the message
    # names the transport ("proxy" / "socks" / "tunnel").
    msg = str(exc).lower()
    return "proxy" in msg or "socks" in msg or "tunnel" in msg


def _status_to_verdict(status: int) -> FetchVerdict:
    if status == 404:
        return FetchVerdict.not_found
    if status == 429:
        return FetchVerdict.rate_limited
    if status >= 400:
        return FetchVerdict.connection_error
    return FetchVerdict.ok


class _TransportFailureError(Exception):
    """Private sentinel — carries a transport failure INTO the breaker context.

    Never escapes `fetch_bytes`; see the comment at the raise site.
    """


#: Verdicts that count as a failure against the injected circuit breaker.
#:
#: Transport failures only. A `404` and a `429` are the SERVER ANSWERING — the host
#: is up and reachable, and tripping a per-host breaker on them would take a healthy
#: host out of service because one URL is missing. `connection_error` is included
#: even though `_status_to_verdict` also produces it for a 5xx: a 5xx is exactly the
#: case a breaker exists for.
_BREAKER_TRIPPING = frozenset(
    {
        FetchVerdict.timeout,
        FetchVerdict.connection_error,
        FetchVerdict.dns_error,
        FetchVerdict.proxy_unavailable,
    }
)


def _failure(url: str, verdict: FetchVerdict) -> FetchOutcome:
    return FetchOutcome(body=b"", content_type="", status_code=0, final_url=url, headers={}, verdict=verdict)


async def _through_breaker(
    url: str,
    do: Callable[[], Awaitable[FetchOutcome]],
    breaker: AbstractAsyncContextManager[object],
) -> FetchOutcome:
    """Run `do` inside `breaker`, letting the breaker SEE a transport failure.

    **The breaker only counts what raises inside its context.** `do` never raises
    — it maps every transport failure to a `FetchVerdict` and returns normally —
    so before 2026-08-02 the breaker exited cleanly on every call and could not
    open. Five consecutive connection failures against a dead host, with
    `default_threshold=2`, left a real `purgatory` breaker `closed` with
    `failure_count=0`: measured, not reasoned about. Every consumer passing
    `breaker=` was carrying a decoration.

    Raising a private sentinel is what lets the breaker record the failure
    without breaking `fetch_bytes`'s never-raises contract: it is caught here and
    the real `FetchOutcome` is returned. The caller cannot observe it — including
    when the breaker's own `__aexit__` propagates rather than swallowing.
    """
    outcome: FetchOutcome | None = None
    try:
        async with breaker:
            outcome = await do()
            if outcome.verdict in _BREAKER_TRIPPING:
                # The raise IS the mechanism here — moving it
                # into a helper would put it outside the breaker context, which
                # is exactly the bug being fixed.
                raise _TransportFailureError  # noqa: TRY301
    except _TransportFailureError:
        if outcome is None:  # pragma: no cover — set immediately before the raise
            return _failure(url, FetchVerdict.connection_error)
        return outcome
    except Exception:  # noqa: BLE001 — the breaker is duck-typed; any open/entry error is a connection failure
        return _failure(url, FetchVerdict.connection_error)
    return outcome


async def _outcome(response: cr.Response, max_body_bytes: int) -> FetchOutcome:
    """Read the streamed response under the body cap and map it to an outcome."""
    url = response.url
    content_type = response.headers.get("content-type", "")
    response_headers = {k: v for k, v in response.headers.items() if v is not None}
    if response.status_code == 304:
        return FetchOutcome(
            body=b"",
            content_type=content_type,
            status_code=304,
            final_url=url,
            headers=response_headers,
            verdict=FetchVerdict.ok,
            conditional_hit=True,
        )
    declared = response.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > max_body_bytes:
        return _failure(url, FetchVerdict.too_large)
    chunks: list[bytes] = []
    size = 0
    async for chunk in response.aiter_content():
        size += len(chunk)
        if size > max_body_bytes:
            return _failure(url, FetchVerdict.too_large)
        chunks.append(chunk)
    return FetchOutcome(
        body=b"".join(chunks),
        content_type=content_type,
        status_code=response.status_code,
        final_url=url,
        headers=response_headers,
        verdict=_status_to_verdict(response.status_code),
    )


async def fetch_bytes(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout_s: float = _DEFAULT_TIMEOUT_S,
    proxy_url: str | None = None,
    cookies: dict[str, str] | None = None,
    conditional_extras: dict[str, str] | None = None,
    impersonate: str = _DEFAULT_IMPERSONATE,
    breaker: AbstractAsyncContextManager[object] | None = None,
    max_body_bytes: int = DEFAULT_MAX_BODY_BYTES,
) -> FetchOutcome:
    """Issue one HTTP GET via curl_cffi with browser TLS impersonation.

    Returns a :class:`FetchOutcome` with a closed :class:`FetchVerdict`; never raises
    on routine failures. On a ``304`` paired with ``conditional_extras`` the result has
    ``conditional_hit=True`` and an empty body — the caller reuses its cached body.

    Cookie values and ``Authorization`` header values must never appear in diagnostic
    output produced by this module.

    Args:
        url: The absolute URL to GET.
        headers: Extra request headers (merged with conditional-GET headers).
        timeout_s: Per-request timeout in seconds.
        proxy_url: Optional proxy applied to both http and https.
        cookies: Optional cookie jar for the request.
        conditional_extras: Cached ``etag`` / ``last_modified`` for conditional GET.
        impersonate: curl_cffi impersonation profile (browser TLS fingerprint).
        breaker: Optional async context manager (a circuit breaker); a raise on entry
            maps to ``connection_error``.
        max_body_bytes: Cap on the response body. A declared ``Content-Length`` above it, or a
            body that grows past it while streaming, ends the read and returns
            ``FetchVerdict.too_large`` with an empty body (the server answered, so it does
            not count against the breaker). Must be positive.
    """
    if max_body_bytes < 1:
        msg = "max_body_bytes must be positive"
        raise ValueError(msg)
    request_headers: dict[str, str] = dict(headers or {})
    request_headers.update(conditional_headers(conditional_extras))

    async def _do() -> FetchOutcome:
        request_kwargs: _RequestOptions = {
            "headers": request_headers,
            "timeout": timeout_s,
            "allow_redirects": True,
            "stream": True,
        }
        if proxy_url:
            request_kwargs["proxies"] = {"http": proxy_url, "https": proxy_url}
        if cookies:
            request_kwargs["cookies"] = dict(cookies)
        # `impersonate` is a wide curl_cffi Literal; keep the public API a plain str and narrow it here.
        async with cr.AsyncSession(impersonate=cast("cr.BrowserTypeLiteral", impersonate)) as session:
            try:
                response = await session.get(url, **request_kwargs)
                try:
                    return await _outcome(response, max_body_bytes)
                finally:
                    await response.aclose()
            except ce.Timeout:
                return _failure(url, FetchVerdict.timeout)
            except ce.DNSError:
                # A DNS-resolution failure. With a proxy set, the target host is
                # resolved by the proxy, so a local DNS failure is the proxy host
                # failing to resolve — a proxy failure, not a dead target. Without
                # a proxy it is a genuine target NXDOMAIN: distinct and terminal
                # (a real browser resolves the same name identically — no retry,
                # no escalation helps it). Must precede the generic
                # `RequestException` catch — `DNSError` is a `ConnectionError`
                # subclass, so ordering is load-bearing.
                return _failure(url, FetchVerdict.proxy_unavailable if proxy_url else FetchVerdict.dns_error)
            except ce.RequestException as exc:
                if proxy_url and _is_proxy_error(exc):
                    return _failure(url, FetchVerdict.proxy_unavailable)
                return _failure(url, FetchVerdict.connection_error)

    if breaker is None:
        return await _do()
    return await _through_breaker(url, _do, breaker)
