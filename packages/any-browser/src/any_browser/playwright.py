from __future__ import annotations

import asyncio
import logging
import os
import sys
import time
from collections import OrderedDict
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Self, TextIO
from urllib.parse import urlparse

from async_scope import cleanup, cleanup_sync

from .base import BackendCookie, RenderedPage, RenderOutcome
from .scroll import scroll_and_retry

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Awaitable, Callable, Coroutine

    from ._driver import Browser, BrowserContext, BrowserLauncher, DriverPage, DriverResponse, PlaywrightLauncher

_DEFAULT_LOG = logging.getLogger("any_browser")

_THIN_FLOOR = 4_096
_CLOSE_S = 10.0

_SCROLL_STABLE_MAX_PASSES = 8


def camoufox_launcher() -> BrowserLauncher:
    from camoufox.async_api import AsyncCamoufox  # noqa: PLC0415

    return AsyncCamoufox(headless=True)


@asynccontextmanager
async def chromium_launch(
    async_playwright_fn: Callable[[], PlaywrightLauncher],
) -> AsyncGenerator[Browser]:
    async with async_playwright_fn() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            yield browser
        finally:
            await cleanup(browser.close, within=_CLOSE_S)


def _cookie_to_playwright(cookie: BackendCookie) -> dict[str, object]:
    out: dict[str, object] = {
        "name": cookie.name,
        "value": cookie.value,
        "domain": cookie.domain,
        "path": cookie.path,
        "expires": cookie.expires if cookie.expires is not None else -1,
        "secure": cookie.secure,
        "httpOnly": cookie.http_only,
    }
    if cookie.samesite is not None:
        out["sameSite"] = cookie.samesite.capitalize()
    return out


_CHALLENGE_STATUSES = (401, 403, 429)


def _is_challenged_subresource(response: DriverResponse) -> bool:
    try:
        return response.request.resource_type in ("xhr", "fetch") and response.status in _CHALLENGE_STATUSES
    except Exception:
        return False


def _summarize_exc(exc: BaseException) -> str:
    name = type(exc).__name__
    lines = str(exc).strip().splitlines()
    first = lines[0].strip() if lines else ""
    return f"{name}: {first}" if first else name


async def _keep(_page: object, html: str) -> str:
    return html


async def _scroll_to_stable(
    page: DriverPage, original_html: str, *, log: logging.Logger, max_passes: int = _SCROLL_STABLE_MAX_PASSES
) -> str:
    log.info("StageStarted", extra={"fields": {"t_ms": 0, "step": "browser_scroll_stable"}})
    start = time.perf_counter()
    best = original_html
    passes = 0
    for _ in range(max_passes):
        passes += 1
        try:
            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            try:
                await page.wait_for_load_state("networkidle", timeout=2_000)
            except Exception:
                await asyncio.sleep(0.5)
            html = await page.content()
        except Exception:
            break
        if len(html) <= len(best):
            break
        best = html
    dur_ms = int((time.perf_counter() - start) * 1000)
    fields = {"t_ms": 0, "step": "browser_scroll_stable", "verdict": "ok", "dur_ms": dur_ms, "extra": {"passes": passes}}
    log.info("StageEnded", extra={"fields": fields})
    return best


class _StderrFilenoShim:
    def __init__(self, real: TextIO, fileno: int) -> None:
        self._real = real
        self._fileno = fileno

    def fileno(self) -> int:
        return self._fileno

    def __getattr__(self, name: str) -> object:
        return getattr(self._real, name)


class PlaywrightBackend:
    def __init__(
        self,
        launch_fn: Callable[[], BrowserLauncher],
        *,
        name: str = "camoufox",
        max_pool: int = 4,
        idle_timeout_s: int = 300,
        page_budget_s: int = 30,
        launch_budget_s: float = 30.0,
        reaper_interval_s: float = 30.0,
        stderr_sink: Callable[[str], Coroutine[object, object, None]] | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.name = name
        self._launch_fn = launch_fn
        self.max_pool = max_pool
        self.idle_timeout_s = idle_timeout_s
        self.page_budget_s = page_budget_s
        self.launch_budget_s = launch_budget_s
        self.reaper_interval_s = reaper_interval_s
        self._log = logger if logger is not None else _DEFAULT_LOG
        self._contexts: OrderedDict[str, _HostContext] = OrderedDict()
        self._launch_cm: BrowserLauncher | None = None
        self._browser: Browser | None = None
        self._lock = asyncio.Lock()
        self._closed = False
        self._eviction_tasks: set[asyncio.Task[None]] = set()
        self._last_activity = time.monotonic()
        self._active_pages = 0
        self._reaper_task: asyncio.Task[None] | None = None
        self._stderr_sink = stderr_sink
        self._stderr_read_fd: int | None = None
        self._stderr_write_fd: int = -1
        self._stderr_buf = b""
        self._stderr_loop: asyncio.AbstractEventLoop | None = None
        self._stderr_tasks: set[asyncio.Task[None]] = set()

    async def render(self, url: str, *, cookies: list[BackendCookie], budget_s: float, js_heavy: bool) -> RenderedPage:
        return await self._render(url, cookies=cookies, budget_s=budget_s, js_heavy=js_heavy, settle=_keep)

    async def render_listing(self, url: str, *, cookies: list[BackendCookie], budget_s: float, js_heavy: bool) -> RenderedPage:

        async def settle(page: DriverPage, html: str) -> str:
            return await _scroll_to_stable(page, html, log=self._log)

        return await self._render(url, cookies=cookies, budget_s=budget_s, js_heavy=js_heavy, settle=settle)

    async def _render(
        self,
        url: str,
        *,
        cookies: list[BackendCookie],
        budget_s: float,
        js_heavy: bool,
        settle: Callable[[DriverPage, str], Awaitable[str]],
    ) -> RenderedPage:
        try:
            await asyncio.wait_for(self._ensure(), timeout=self.launch_budget_s)
        except TimeoutError:
            await self._abort_launch()
            detail = f"browser launch timed out after {self.launch_budget_s:.0f}s"
            return RenderedPage(outcome=RenderOutcome.unavailable, final_url=url, detail=detail)
        except ImportError as exc:
            return RenderedPage(outcome=RenderOutcome.unavailable, final_url=url, detail=f"engine not installed: {exc}")
        except Exception as exc:
            return RenderedPage(outcome=RenderOutcome.unavailable, final_url=url, detail=f"browser launch failed: {exc}")

        wall_start = time.perf_counter()
        blocked: list[int] = []

        def _on_response(response: DriverResponse) -> None:
            if _is_challenged_subresource(response):
                blocked.append(1)

        try:
            async with self.acquire(url) as page:
                page.on("response", _on_response)
                if cookies:
                    await page.context.add_cookies([_cookie_to_playwright(c) for c in cookies])
                try:
                    response = await asyncio.wait_for(page.goto(url, wait_until="networkidle"), timeout=budget_s)
                    status_code = response.status if response is not None else 200
                    final_url = page.url or url
                    remaining = max(1.0, budget_s - (time.perf_counter() - wall_start))
                    html = await asyncio.wait_for(page.content(), timeout=remaining)
                except TimeoutError:
                    return RenderedPage(
                        outcome=RenderOutcome.timeout,
                        final_url=url,
                        js_executed=True,
                        wall_ms=_ms(wall_start),
                        subresource_blocks=len(blocked),
                    )
                if len(html) < _THIN_FLOOR and js_heavy:
                    html = await scroll_and_retry(page, html, log=self._log)
                html = await settle(page, html)
        except Exception as exc:
            return RenderedPage(
                outcome=RenderOutcome.error,
                final_url=url,
                js_executed=True,
                wall_ms=_ms(wall_start),
                detail=_summarize_exc(exc),
                subresource_blocks=len(blocked),
            )

        return RenderedPage(
            outcome=RenderOutcome.ok,
            html=html,
            final_url=final_url,
            status_code=status_code,
            js_executed=True,
            wall_ms=_ms(wall_start),
            bytes_transferred=len(html),
            subresource_blocks=len(blocked),
        )

    async def _ensure(self) -> None:
        if self._browser is not None:
            return
        async with self._lock:
            if self._browser is not None:
                return
            self._launch_cm = self._launch_fn()
            saved_stderr = self._install_stderr_capture()
            try:
                self._browser = await self._launch_cm.__aenter__()
            finally:
                self._restore_stderr(saved_stderr)
            self._begin_stderr_drain()
            self._last_activity = time.monotonic()
            self._start_reaper_locked()

    def _install_stderr_capture(self) -> TextIO | None:
        if self._stderr_sink is None:
            return None
        read_fd, write_fd = os.pipe()
        os.set_blocking(read_fd, False)
        self._stderr_read_fd = read_fd
        self._stderr_write_fd = write_fd
        real = sys.stderr
        sys.stderr = _StderrFilenoShim(real, write_fd)
        return real

    def _restore_stderr(self, saved: TextIO | None) -> None:
        if self._stderr_sink is None or self._stderr_read_fd is None:
            return
        sys.stderr = saved
        os.close(self._stderr_write_fd)

    def _begin_stderr_drain(self) -> None:
        if self._stderr_sink is None or self._stderr_read_fd is None:
            return
        self._stderr_loop = asyncio.get_running_loop()
        self._stderr_loop.add_reader(self._stderr_read_fd, self._on_stderr_readable)

    def _on_stderr_readable(self) -> None:
        read_fd = self._stderr_read_fd
        if read_fd is None:
            return
        try:
            chunk = os.read(read_fd, 65536)
        except BlockingIOError:
            return
        except OSError:
            self._stop_stderr_capture()
            return
        if not chunk:
            self._stop_stderr_capture()
            return
        self._stderr_buf += chunk
        *lines, self._stderr_buf = self._stderr_buf.split(b"\n")
        for raw in lines:
            # lossy-ok: display
            line = raw.decode("utf-8", "replace").rstrip("\r")
            if line:
                self._emit_stderr_line(line)

    def _emit_stderr_line(self, line: str) -> None:
        sink = self._stderr_sink
        loop = self._stderr_loop
        if sink is None or loop is None:
            return
        task = loop.create_task(sink(line))
        self._stderr_tasks.add(task)
        task.add_done_callback(self._stderr_tasks.discard)

    def _stop_stderr_capture(self) -> None:
        read_fd = self._stderr_read_fd
        if read_fd is None:
            return
        if self._stderr_buf:
            # lossy-ok: display
            line = self._stderr_buf.decode("utf-8", "replace").rstrip("\r")
            self._stderr_buf = b""
            if line:
                self._emit_stderr_line(line)
        self._stderr_read_fd = None
        loop = self._stderr_loop
        steps: list[Callable[[], object]] = [lambda: os.close(read_fd)]
        if loop is not None:
            steps.insert(0, lambda: loop.remove_reader(read_fd))
        cleanup_sync(*steps)

    async def start(self) -> None:
        await self._ensure()

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        await self._cancel_reaper()
        self._stop_stderr_capture()
        async with self._lock:
            await self._teardown_engine_locked()

    async def _teardown_engine_locked(self) -> None:
        contexts = [host_ctx.context.close for host_ctx in self._contexts.values()]
        launch_cm, evictions = self._launch_cm, list(self._eviction_tasks)
        self._contexts.clear()
        self._launch_cm = None
        self._browser = None
        steps: list[Callable[[], object]] = [*contexts, lambda: asyncio.gather(*evictions)]
        if launch_cm is not None:
            steps.append(lambda: launch_cm.__aexit__(None, None, None))
        await cleanup(*steps, within=_CLOSE_S)

    async def _abort_launch(self) -> None:
        async with self._lock:
            await self._teardown_engine_locked()

    def _start_reaper_locked(self) -> None:
        if self._reaper_task is not None and not self._reaper_task.done():
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._reaper_task = loop.create_task(self._reap_idle_loop())

    async def _cancel_reaper(self) -> None:
        task = self._reaper_task
        self._reaper_task = None
        if task is not None and not task.done():
            task.cancel()
            await asyncio.wait([task])
            if not task.cancelled() and (failure := task.exception()) is not None:
                raise failure

    async def _reap_idle_loop(self) -> None:
        while not self._closed:
            await asyncio.sleep(self.reaper_interval_s)
            async with self._lock:
                if self._closed or self._browser is None:
                    return
                idle_for = time.monotonic() - self._last_activity
                if self._active_pages > 0 or idle_for <= self.idle_timeout_s:
                    continue
                await self._teardown_engine_locked()
                return

    async def __aenter__(self) -> Self:
        await self._ensure()
        return self

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> None:
        await self.close()

    @asynccontextmanager
    async def acquire(self, url: str) -> AsyncGenerator[DriverPage]:
        host = urlparse(url).hostname or "_default"
        page = await self._open_page(host)
        self._active_pages += 1
        self._last_activity = time.monotonic()
        try:
            yield page
        finally:
            self._active_pages -= 1
            self._last_activity = time.monotonic()
            await cleanup(page.close, within=_CLOSE_S)

    async def _open_page(self, host: str) -> DriverPage:
        async with self._lock:
            self._evict_idle_locked()
            host_ctx = self._contexts.get(host)
            if host_ctx is None:
                host_ctx = await self._create_host_context_locked(host)
            else:
                self._contexts.move_to_end(host)
            host_ctx.last_used = time.monotonic()
            return await host_ctx.context.new_page()

    async def _create_host_context_locked(self, host: str) -> _HostContext:
        if self._browser is None:
            msg = "PlaywrightBackend not started"
            raise RuntimeError(msg)
        while len(self._contexts) >= self.max_pool:
            evicted_host, evicted = self._contexts.popitem(last=False)
            await cleanup(evicted.context.close, within=_CLOSE_S)
            del evicted_host
        context = await self._browser.new_context()
        host_ctx = _HostContext(context=context, last_used=time.monotonic())
        self._contexts[host] = host_ctx
        return host_ctx

    def _evict_idle_locked(self) -> None:
        now = time.monotonic()
        stale = [h for h, c in self._contexts.items() if now - c.last_used > self.idle_timeout_s]
        for host in stale:
            ctx = self._contexts.pop(host)
            task = asyncio.get_running_loop().create_task(cleanup(ctx.context.close, within=_CLOSE_S))
            self._eviction_tasks.add(task)
            task.add_done_callback(self._eviction_tasks.discard)


def _ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


class _HostContext:
    __slots__ = ("context", "last_used")

    def __init__(self, *, context: BrowserContext, last_used: float) -> None:
        self.context = context
        self.last_used = last_used
