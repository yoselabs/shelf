from __future__ import annotations

from typing import TYPE_CHECKING

from .playwright import chromium_launch

if TYPE_CHECKING:
    from ._driver import BrowserLauncher


def patchright_launcher() -> BrowserLauncher:
    from patchright.async_api import async_playwright  # noqa: PLC0415

    return chromium_launch(async_playwright)
