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


class _RequestOptions(TypedDict, closed=True):
    headers: dict[str, str]
    timeout: float
    allow_redirects: bool
    stream: bool
    proxies: NotRequired[ProxySpec]
    cookies: NotRequired[dict[str, str]]


_DEFAULT_IMPERSONATE = "chrome120"
_DEFAULT_TIMEOUT_S = 10.0
DEFAULT_MAX_BODY_BYTES = 64 * 1024 * 1024


def conditional_headers(extras: dict[str, str] | None) -> dict[str, str]:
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
    pass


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
    outcome: FetchOutcome | None = None
    try:
        async with breaker:
            outcome = await do()
            if outcome.verdict in _BREAKER_TRIPPING:
                raise _TransportFailureError  # noqa: TRY301
    except _TransportFailureError:
        if outcome is None:  # pragma: no cover
            return _failure(url, FetchVerdict.connection_error)
        return outcome
    except Exception:  # noqa: BLE001
        return _failure(url, FetchVerdict.connection_error)
    return outcome


async def _outcome(response: cr.Response, max_body_bytes: int) -> FetchOutcome:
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
                return _failure(url, FetchVerdict.proxy_unavailable if proxy_url else FetchVerdict.dns_error)
            except ce.RequestException as exc:
                if proxy_url and _is_proxy_error(exc):
                    return _failure(url, FetchVerdict.proxy_unavailable)
                return _failure(url, FetchVerdict.connection_error)

    if breaker is None:
        return await _do()
    return await _through_breaker(url, _do, breaker)
