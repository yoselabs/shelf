from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, Self, runtime_checkable


class RenderOutcome(StrEnum):
    ok = "ok"
    timeout = "timeout"
    error = "error"
    unavailable = "unavailable"


@dataclass(frozen=True, slots=True)
class BackendCookie:
    name: str
    value: str
    domain: str
    path: str
    expires: float | None
    secure: bool
    http_only: bool
    samesite: str | None


@dataclass(frozen=True, slots=True)
class RenderedPage:
    outcome: RenderOutcome
    html: str = ""
    final_url: str = ""
    status_code: int = 0
    js_executed: bool = False
    wall_ms: int = 0
    bytes_transferred: int = 0
    detail: str = ""
    subresource_blocks: int = 0


@runtime_checkable
class BrowserBackend(Protocol):
    name: str

    async def render(
        self,
        url: str,
        *,
        cookies: list[BackendCookie],
        budget_s: float,
        js_heavy: bool,
    ) -> RenderedPage: ...

    async def render_listing(
        self,
        url: str,
        *,
        cookies: list[BackendCookie],
        budget_s: float,
        js_heavy: bool,
    ) -> RenderedPage: ...

    async def __aenter__(self) -> Self: ...

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> None: ...
