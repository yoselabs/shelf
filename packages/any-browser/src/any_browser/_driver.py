"""The slice of the Playwright API this package calls, as structural types.

Playwright (and its drop-ins Patchright and Camoufox) are optional dependencies, absent from the
shared venv, so their own types cannot be imported here. These Protocols name exactly what the
backend uses; the real objects satisfy them by shape, the test fakes the same way.
"""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from typing import TYPE_CHECKING, Protocol, TypeAlias

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping, Sequence


class Request(Protocol):
    @property
    def resource_type(self) -> str: ...


class DriverResponse(Protocol):
    @property
    def status(self) -> int: ...
    @property
    def request(self) -> Request: ...


class DriverPage(Protocol):
    @property
    def url(self) -> str: ...
    @property
    def context(self) -> BrowserContext: ...
    def on(self, event: str, handler: Callable[[DriverResponse], None]) -> None: ...
    def goto(self, url: str, *, wait_until: str) -> Awaitable[DriverResponse | None]: ...
    def content(self) -> Awaitable[str]: ...
    def evaluate(self, expression: str) -> Awaitable[object]: ...
    def wait_for_load_state(self, state: str, *, timeout: float) -> Awaitable[None]: ...
    def close(self) -> Awaitable[None]: ...


class BrowserContext(Protocol):
    def add_cookies(self, cookies: Sequence[Mapping[str, object]]) -> Awaitable[None]: ...
    def new_page(self) -> Awaitable[DriverPage]: ...
    def close(self) -> Awaitable[None]: ...


class Browser(Protocol):
    def new_context(self) -> Awaitable[BrowserContext]: ...
    def close(self) -> Awaitable[None]: ...


class ChromiumType(Protocol):
    def launch(self, *, headless: bool) -> Awaitable[Browser]: ...


class PlaywrightApi(Protocol):
    @property
    def chromium(self) -> ChromiumType: ...


BrowserLauncher: TypeAlias = AbstractAsyncContextManager[Browser]
"""An async context manager whose ``__aenter__`` returns a :class:`Browser`."""

PlaywrightLauncher: TypeAlias = AbstractAsyncContextManager[PlaywrightApi]
"""``async_playwright()``: enters to the API object, not a Browser."""
