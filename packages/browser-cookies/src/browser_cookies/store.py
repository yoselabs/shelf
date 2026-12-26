from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from .models import ChromeCookieAccessError, CookieAccessError, CookieRow, SameSite

if TYPE_CHECKING:
    from collections.abc import Callable
    from http.cookiejar import Cookie, CookieJar

CookieSource = Literal[
    "chrome",
    "chromium",
    "brave",
    "edge",
    "firefox",
    "safari",
    "vivaldi",
    "opera",
    "opera_gx",
]


def _dispatch(source: CookieSource) -> Callable[..., CookieJar]:
    try:
        import browser_cookie3 as bc3  # noqa: PLC0415
    except ModuleNotFoundError as err:
        msg = "reading browser cookies needs the [read] extra — install browser-cookies[read] (a local-only feature)"
        raise CookieAccessError(msg) from err

    table: dict[str, Callable[..., CookieJar]] = {
        "chrome": bc3.chrome,
        "chromium": bc3.chromium,
        "brave": bc3.brave,
        "edge": bc3.edge,
        "firefox": bc3.firefox,
        "safari": bc3.safari,
        "vivaldi": bc3.vivaldi,
        "opera": bc3.opera,
        "opera_gx": bc3.opera_gx,
    }
    try:
        return table[source]
    except KeyError as err:
        msg = f"Unsupported cookie source: {source!r}"
        raise CookieAccessError(msg) from err


def _samesite(cookie: Cookie) -> SameSite:
    raw = cookie.get_nonstandard_attr("SameSite") or cookie.get_nonstandard_attr("samesite")
    if raw is None:
        return None
    s = raw.lower()
    if s == "lax":
        return "lax"
    if s == "strict":
        return "strict"
    if s == "none":
        return "none"
    return None


def _to_row(cookie: Cookie) -> CookieRow:
    expires = cookie.expires or None
    is_secure = 1 if cookie.secure else 0
    is_httponly = 1 if cookie.has_nonstandard_attr("HttpOnly") else 0
    return CookieRow(
        host_key=cookie.domain or "",
        name=cookie.name or "",
        value=cookie.value or "",
        path=cookie.path or "/",
        expires_utc=expires,
        is_secure=is_secure,
        is_httponly=is_httponly,
        samesite=_samesite(cookie),
    )


def read_cookies(
    source: CookieSource,
    profile: str | None = None,  # noqa: ARG001
    domain: str | None = None,
) -> list[CookieRow]:
    fn = _dispatch(source)
    try:
        jar: CookieJar = fn(domain_name=domain or "")
    except CookieAccessError:
        raise
    except Exception as err:
        msg = f"Failed to read {source} cookies ({type(err).__name__})"
        raise CookieAccessError(msg) from err
    return [_to_row(c) for c in jar]


__all__ = ("ChromeCookieAccessError", "CookieAccessError", "CookieSource", "read_cookies")
