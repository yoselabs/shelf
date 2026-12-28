from __future__ import annotations

import asyncio
import os
import time
from contextlib import suppress
from pathlib import Path
from typing import TYPE_CHECKING, Self, cast

from async_scope import cleanup

from .base import BackendCookie, RenderedPage, RenderOutcome
from .playwright import _CHALLENGE_STATUSES, _CLOSE_S, _SCROLL_STABLE_MAX_PASSES, _THIN_FLOOR, _keep, _ms, _summarize_exc

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping
    from types import ModuleType

    import zendriver as zd

_SAMESITE = {"strict": "STRICT", "lax": "LAX", "none": "NONE"}

_EXECUTABLE_ENV = "ANY_BROWSER_EXECUTABLE_PATH"
_PLAYWRIGHT_PATH_ENV = "PLAYWRIGHT_BROWSERS_PATH"

_CONTAINER_ARGS = ("--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu")
_CONFIG_ADDABLE_ARGS = ("--disable-dev-shm-usage", "--disable-gpu")


def _resolve_executable(env: Mapping[str, str]) -> str | None:
    explicit = env.get(_EXECUTABLE_ENV, "").strip()
    if explicit:
        return explicit
    root = env.get(_PLAYWRIGHT_PATH_ENV, "").strip()
    if not root:
        return None
    base = Path(root)
    if not base.is_dir():
        return None
    candidates = sorted(
        (p for p in base.glob("chromium*/chrome-linux*/chrome") if p.is_file() and os.access(p, os.X_OK)),
        key=lambda p: p.parts,
    )
    return str(candidates[-1]) if candidates else None


def _is_challenged_cdp_response(event: object) -> bool:
    try:
        rtype = getattr(event, "type_", None)
        name = (getattr(rtype, "name", None) or str(rtype)).upper()
        status = getattr(getattr(event, "response"), "status")  # noqa: B009
    except Exception:
        return False
    else:
        return name in ("XHR", "FETCH") and status in _CHALLENGE_STATUSES


def _cookie_to_cdp(cookie: BackendCookie, cdp: ModuleType) -> zd.cdp.network.CookieParam:
    same_site = None
    if cookie.samesite is not None:
        enum_name = _SAMESITE.get(cookie.samesite.lower())
        if enum_name is not None:
            same_site = getattr(cdp.network.CookieSameSite, enum_name)
    return cast(
        "zd.cdp.network.CookieParam",
        cdp.network.CookieParam(
            name=cookie.name,
            value=cookie.value,
            domain=cookie.domain,
            path=cookie.path,
            expires=cookie.expires,
            secure=cookie.secure,
            http_only=cookie.http_only,
            same_site=same_site,
        ),
    )


async def _scroll_and_retry_cdp(tab: zd.Tab, original_html: str) -> str:
    larger = original_html
    with suppress(Exception):
        for _ in range(4):
            await tab.scroll_down(150)
        await asyncio.sleep(2.0)
        retry_html = await tab.get_content()
        if len(retry_html) > len(original_html):
            larger = retry_html
    return larger


async def _scroll_to_stable_cdp(tab: zd.Tab, original_html: str, *, max_passes: int = _SCROLL_STABLE_MAX_PASSES) -> str:
    best = original_html
    for _ in range(max_passes):
        try:
            await tab.scroll_down(150)
            await asyncio.sleep(2.0)
            html = await tab.get_content()
        except Exception:
            break
        if len(html) <= len(best):
            break
        best = html
    return best


def _stat_binary(path: str) -> tuple[bool, bool]:
    return Path(path).is_file(), os.access(path, os.X_OK)


async def _launch_diagnostics(executable: str | None) -> str:  # noqa: PLR0911
    if not executable:
        return " (no Chromium resolved: set ANY_BROWSER_EXECUTABLE_PATH, or PLAYWRIGHT_BROWSERS_PATH to a Playwright-managed install)"
    exists, runnable = await asyncio.to_thread(_stat_binary, executable)
    if not exists:
        return f" (resolved binary does not exist: {executable})"
    if not runnable:
        return f" (resolved binary is not executable: {executable})"
    try:
        proc = await asyncio.create_subprocess_exec(
            executable,
            "--version",
            *_CONTAINER_ARGS,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=10.0)
        except TimeoutError:
            with suppress(ProcessLookupError):
                proc.kill()
            return f" (probe timed out running {executable} --version)"
    except Exception as exc:
        return f" (probe failed: {_summarize_exc(exc)})"
    # lossy-ok: display
    text = (out or b"").decode("utf-8", "replace").strip()
    if proc.returncode == 0:
        return f" (binary OK: {text or executable}; failure is in the CDP handshake, not the binary)"
    return f" (binary exited {proc.returncode}: {text[:400] or '<no output>'})"


class ZendriverBackend:
    def __init__(self, *, env: Mapping[str, str], name: str = "zendriver", page_budget_s: int = 30) -> None:
        self.name = name
        self._env = env
        self.page_budget_s = page_budget_s

    async def render(self, url: str, *, cookies: list[BackendCookie], budget_s: float, js_heavy: bool) -> RenderedPage:
        return await self._render(url, cookies=cookies, budget_s=budget_s, js_heavy=js_heavy, settle=_keep)

    async def render_listing(self, url: str, *, cookies: list[BackendCookie], budget_s: float, js_heavy: bool) -> RenderedPage:

        async def settle(tab: zd.Tab, html: str) -> str:
            return await _scroll_to_stable_cdp(tab, html)

        return await self._render(url, cookies=cookies, budget_s=budget_s, js_heavy=js_heavy, settle=settle)

    async def _render(
        self,
        url: str,
        *,
        cookies: list[BackendCookie],
        budget_s: float,
        js_heavy: bool,
        settle: Callable[[zd.Tab, str], Awaitable[str]],
    ) -> RenderedPage:
        try:
            import zendriver as zd  # noqa: PLC0415
        except ImportError as exc:
            return RenderedPage(outcome=RenderOutcome.unavailable, final_url=url, detail=f"engine not installed: {exc}")

        wall_start = time.perf_counter()
        browser: zd.Browser | None = None
        blocked: list[int] = []
        try:
            executable = _resolve_executable(self._env)
            try:
                config = zd.Config(headless=True)
                if executable:
                    config.browser_executable_path = executable
                config.sandbox = False
                for arg in _CONFIG_ADDABLE_ARGS:
                    config.add_argument(arg)
                config.browser_connection_timeout = 1.0
                config.browser_connection_max_tries = 15
                browser = await zd.start(config=config)
            except Exception as exc:
                return RenderedPage(
                    outcome=RenderOutcome.unavailable,
                    final_url=url,
                    detail=f"browser launch failed: {exc}{await _launch_diagnostics(executable)}",
                )

            if cookies:
                await browser.cookies.set_all([_cookie_to_cdp(c, zd.cdp) for c in cookies])

            try:
                html, final_url = await asyncio.wait_for(
                    self._navigate(browser, url, js_heavy=js_heavy, settle=settle, blocked=blocked),
                    timeout=budget_s,
                )
            except TimeoutError:
                return RenderedPage(
                    outcome=RenderOutcome.timeout,
                    final_url=url,
                    js_executed=True,
                    wall_ms=_ms(wall_start),
                    subresource_blocks=len(blocked),
                )
        except Exception as exc:
            return RenderedPage(
                outcome=RenderOutcome.error,
                final_url=url,
                js_executed=True,
                wall_ms=_ms(wall_start),
                detail=_summarize_exc(exc),
                subresource_blocks=len(blocked),
            )
        finally:
            if browser is not None:
                await cleanup(browser.stop, within=_CLOSE_S)

        return RenderedPage(
            outcome=RenderOutcome.ok,
            html=html,
            final_url=final_url,
            status_code=200,
            js_executed=True,
            wall_ms=_ms(wall_start),
            bytes_transferred=len(html),
            subresource_blocks=len(blocked),
        )

    async def _navigate(
        self,
        browser: zd.Browser,
        url: str,
        *,
        js_heavy: bool,
        settle: Callable[[zd.Tab, str], Awaitable[str]],
        blocked: list[int] | None = None,
    ) -> tuple[str, str]:
        import zendriver as zd  # noqa: PLC0415

        tab = await browser.get("about:blank")
        if blocked is not None and hasattr(zd.cdp.network, "ResponseReceived"):

            def _on_cdp_response(event: object) -> None:
                if _is_challenged_cdp_response(event):
                    blocked.append(1)

            await tab.send(zd.cdp.network.enable())
            tab.add_handler(zd.cdp.network.ResponseReceived, _on_cdp_response)
        await tab.get(url)
        await tab.wait_for_ready_state("complete", timeout=self.page_budget_s)
        html = await tab.get_content()
        if len(html) < _THIN_FLOOR and js_heavy:
            html = await _scroll_and_retry_cdp(tab, html)
        html = await settle(tab, html)
        return html, tab.url or url

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> None:
        return None
