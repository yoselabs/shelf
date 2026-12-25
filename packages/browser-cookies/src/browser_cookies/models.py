from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

SameSite = Literal["lax", "strict", "none"] | None


@dataclass(slots=True, frozen=True)
class CookieRow:
    host_key: str
    name: str
    value: str
    path: str
    expires_utc: int | None
    is_secure: int
    is_httponly: int
    samesite: SameSite


class CookieAccessError(RuntimeError):
    pass


class ChromeCookieAccessError(CookieAccessError):
    pass


__all__ = ("ChromeCookieAccessError", "CookieAccessError", "CookieRow", "SameSite")
