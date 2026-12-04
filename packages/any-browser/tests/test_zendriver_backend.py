"""ZendriverBackend — CDP adapter outcome mapping.

Tests inject a fake `zendriver` module (no real Chromium/CDP). Real-binary
coverage rides the bake-off + the `browser`-marked smoke. Mirrors
`test_playwright_backend.py`'s render-outcome section.
"""

from __future__ import annotations

import asyncio
import shutil
import sys
import types
from typing import TYPE_CHECKING, TypedDict

import pytest
from any_browser import BackendCookie, RenderOutcome
from any_browser.zendriver import (
    ZendriverBackend,
    _is_challenged_cdp_response,
    _resolve_executable,
)

if TYPE_CHECKING:
    from collections.abc import Callable


class _FakeResourceType:
    """Stand-in for `cdp.network.ResourceType.<MEMBER>` — read by `.name`."""

    def __init__(self, name: str) -> None:
        self.name = name


class _FakeResponseEvent:
    """A `Network.responseReceived` event: `type_` (ResourceType) + `response.status`."""

    def __init__(self, resource_type: str, status: int) -> None:
        self.type_ = _FakeResourceType(resource_type)
        self.response = types.SimpleNamespace(status=status)


class _FakeTab:
    def __init__(
        self,
        html: str,
        *,
        content_exc: Exception | None = None,
        content_sleep: float = 0.0,
        responses: list[_FakeResponseEvent] | None = None,
    ) -> None:
        self.url = "https://example.com/final"
        self._html = html
        self._content_exc = content_exc
        self._content_sleep = content_sleep
        # Events the browser "receives" during navigation; dispatched to any
        # registered ResponseReceived handler when `get(url)` is called — the
        # fake's stand-in for real CDP network traffic arriving on load.
        self._responses = responses or []
        self._handlers: list[Callable[..., object]] = []
        self.enabled_network = False

    async def send(self, command: object) -> None:
        # `zd.cdp.network.enable()` and friends — the fake accepts and records.
        self.enabled_network = True

    def add_handler(self, event_type: object, handler: Callable[..., object]) -> None:
        self._handlers.append(handler)

    async def get(self, url: str = "about:blank", new_tab: bool = False, new_window: bool = False) -> _FakeTab:
        # Navigation: fire the seeded responses at every registered handler,
        # mirroring events arriving as the page loads.
        for handler in self._handlers:
            for event in self._responses:
                handler(event)
        return self

    async def wait_for_ready_state(self, until: str = "complete", timeout: int = 10) -> bool:  # noqa: ASYNC109 - mirrors zendriver's real Tab signature
        return True

    async def get_content(self) -> str:
        if self._content_sleep:
            await asyncio.sleep(self._content_sleep)
        if self._content_exc is not None:
            raise self._content_exc
        return self._html

    async def scroll_down(self, amount: int = 25, speed: int = 800) -> None:
        return None


class _FakeCookieJar:
    def __init__(self) -> None:
        self.set_calls: list[list[object]] = []

    async def set_all(self, cookies: list[object]) -> None:
        self.set_calls.append(cookies)


class _FakeBrowser:
    def __init__(self, tab: _FakeTab) -> None:
        self._tab = tab
        self.cookies = _FakeCookieJar()
        self.stopped = False

    async def get(self, url: str = "about:blank", new_tab: bool = False, new_window: bool = False) -> _FakeTab:
        return self._tab

    async def stop(self) -> None:
        self.stopped = True


class _CookieSameSite:
    STRICT = "Strict"
    LAX = "Lax"
    NONE = "None"


class _CookieParam:
    def __init__(self, **kw: object) -> None:
        self.kw = kw


class _FakeConfig:
    """Mirrors the real `zd.Config` surface the backend touches.

    `browser_executable_path` + `add_argument` + `sandbox` are part of the
    genuine API (verified against the installed zendriver 0.15.3); the real
    default is an auto-discovered SYSTEM Chrome path, which is precisely why a
    container with only a Playwright-managed Chromium finds nothing.

    `add_argument` REJECTS `--no-sandbox` exactly as the real one does — that
    fidelity is load-bearing: the permissive earlier fake let the robust rung
    ship a launch that raised `ValueError` on every real call, dead on arrival
    on this zendriver version. `test_fake_config_matches_real_add_argument`
    keeps this class honest against the installed library on every commit, so
    the fidelity cannot silently rot when zendriver is upgraded.
    """

    _REJECTED = ("headless", "data-dir", "data_dir", "no-sandbox", "no_sandbox", "lang")

    def __init__(self, headless: bool = False) -> None:
        self.headless = headless
        self.browser_connection_timeout = 0.25
        self.browser_connection_max_tries = 10
        self.browser_executable_path = "/system/chrome"
        self.sandbox = True
        self.arguments: list[str] = []

    def add_argument(self, arg: str) -> None:
        if any(x in arg.lower() for x in self._REJECTED):
            raise ValueError(f'"{arg}" not allowed. please use one of the attributes of the Config object to set it')  # noqa: EM102 — verbatim mirror of the real zendriver.Config error
        self.arguments.append(arg)


class _FakeHolder(TypedDict, total=False):
    config: _FakeConfig
    browser: _FakeBrowser


def _install_fake_zendriver(
    monkeypatch: pytest.MonkeyPatch,
    *,
    tab: _FakeTab | None = None,
    start_exc: Exception | None = None,
    import_error: bool = False,
) -> _FakeHolder:
    """Inject a fake `zendriver` module; return a holder exposing the browser."""
    holder: _FakeHolder = {}
    if import_error:
        monkeypatch.setitem(sys.modules, "zendriver", None)  # `import zendriver` → ImportError
        return holder

    mod = types.ModuleType("zendriver")

    async def _start(*, config: _FakeConfig) -> _FakeBrowser:
        holder["config"] = config  # captured even on failure, for launch assertions
        if start_exc is not None:
            raise start_exc
        browser = _FakeBrowser(tab or _FakeTab("<html></html>"))
        holder["browser"] = browser
        return browser

    cdp = types.SimpleNamespace(
        network=types.SimpleNamespace(
            CookieParam=_CookieParam,
            CookieSameSite=_CookieSameSite,
            enable=lambda: object(),  # noqa: PLW0108 — factory returning a fresh sendable command per call, mirroring the real cdp API
            ResponseReceived=object(),  # handler key; the fake dispatches by registration, not key
        )
    )
    mod.Config = _FakeConfig  # pyrefly: ignore[missing-attribute]
    mod.start = _start  # pyrefly: ignore[missing-attribute]
    mod.cdp = cdp  # pyrefly: ignore[missing-attribute]
    monkeypatch.setitem(sys.modules, "zendriver", mod)
    return holder


@pytest.mark.parametrize(
    "arg",
    [
        "--no-sandbox",  # the one that shipped a dead rung — real Config rejects it
        "--headless=new",
        "--user-data-dir=/tmp/x",
        "--lang=en-US",
        "--disable-dev-shm-usage",  # accepted by both
        "--disable-gpu",  # accepted by both
        "--window-size=1920,1080",  # accepted by both
    ],
)
def test_fake_config_matches_real_add_argument(arg: str) -> None:
    """The fake `Config.add_argument` accepts/rejects EXACTLY what the real one does.

    This is the standing, non-endogenous half of the H2 fake audit: the real
    installed `zendriver.Config` is the exogenous witness, so the fake cannot
    drift laxer than reality without this going red — which is precisely the
    failure that let `--no-sandbox` ship a dead robust rung. It fires on a
    zendriver upgrade that changes the rejection set, the moment `uv.lock`
    moves, not months later by accident. Imports `zendriver.Config` only (no
    browser launch), so it runs in the DEFAULT gate, every commit.
    """
    zd = pytest.importorskip("zendriver")

    def _outcome(cfg: object) -> str:
        try:
            cfg.add_argument(arg)  # pyrefly: ignore[missing-attribute]
        except ValueError:
            return "rejected"
        else:
            return "accepted"

    # A browser path stops Config hunting for an installed Chrome (none in the gate
    # container); add_argument never looks at it.
    real = _outcome(zd.Config(headless=True, browser_executable_path="/nonexistent/chrome"))
    fake = _outcome(_FakeConfig(headless=True))
    assert fake == real, (
        f"fake Config.add_argument({arg!r}) → {fake}, but the real "
        f"zendriver.Config → {real}. The fake has drifted from reality; "
        "a laxer fake is exactly how the dead --no-sandbox rung tested green."
    )


@pytest.mark.asyncio
async def test_render_ok_returns_html(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_fake_zendriver(monkeypatch, tab=_FakeTab("<html><body>" + ("ok " * 100) + "</body></html>"))
    backend = ZendriverBackend(env={})
    page = await backend.render("https://example.com/", cookies=[], budget_s=5.0, js_heavy=False)
    assert page.outcome is RenderOutcome.ok
    assert page.js_executed is True
    assert page.status_code == 200
    assert "ok ok" in page.html
    assert page.final_url == "https://example.com/final"
    assert page.bytes_transferred == len(page.html)


@pytest.mark.asyncio
async def test_render_counts_challenged_subresources(monkeypatch: pytest.MonkeyPatch) -> None:
    """The walled-API fake-empty signal: a 200 shell whose data XHR was 403'd.

    This is the whole reason the fix exists — before it, `subresource_blocks`
    was permanently 0 on the robust rung, so `actions/empty.py` could promote a
    walled 200 to an `ok` 'no results' answer (an ADR-0009-class silent miss)
    whenever zendriver was the second retrieval.
    """
    tab = _FakeTab(
        "<html><body>0 results</body></html>",
        responses=[
            _FakeResponseEvent("XHR", 403),  # the walled data API
            _FakeResponseEvent("FETCH", 429),  # a rate-limited fetch
            _FakeResponseEvent("SCRIPT", 200),  # ordinary asset — ignored
            _FakeResponseEvent("XHR", 200),  # a healthy XHR — ignored
        ],
    )
    _install_fake_zendriver(monkeypatch, tab=tab)
    page = await ZendriverBackend(env={}).render("https://shop.example/search?q=x", cookies=[], budget_s=5.0, js_heavy=False)
    assert page.outcome is RenderOutcome.ok
    assert page.subresource_blocks == 2  # only the challenged XHR + fetch count


@pytest.mark.asyncio
async def test_render_clean_page_reports_zero_blocks(monkeypatch: pytest.MonkeyPatch) -> None:
    """No challenged subresources → 0, the genuine-empty case that MAY promote."""
    tab = _FakeTab(
        "<html><body>0 results</body></html>",
        responses=[_FakeResponseEvent("XHR", 200), _FakeResponseEvent("DOCUMENT", 200)],
    )
    _install_fake_zendriver(monkeypatch, tab=tab)
    page = await ZendriverBackend(env={}).render("https://shop.example/search?q=x", cookies=[], budget_s=5.0, js_heavy=False)
    assert page.outcome is RenderOutcome.ok
    assert page.subresource_blocks == 0


def test_is_challenged_cdp_response_matches_playwright_semantics() -> None:
    """The predicate agrees with the Playwright side: challenged XHR/fetch only."""
    assert _is_challenged_cdp_response(_FakeResponseEvent("XHR", 403)) is True
    assert _is_challenged_cdp_response(_FakeResponseEvent("FETCH", 401)) is True
    assert _is_challenged_cdp_response(_FakeResponseEvent("XHR", 429)) is True
    assert _is_challenged_cdp_response(_FakeResponseEvent("XHR", 200)) is False  # not challenged
    assert _is_challenged_cdp_response(_FakeResponseEvent("SCRIPT", 403)) is False  # not a subresource fetch
    assert _is_challenged_cdp_response(object()) is False  # shape surprise → never fails


@pytest.mark.asyncio
async def test_render_seeds_cookies_before_navigation(monkeypatch: pytest.MonkeyPatch) -> None:
    holder = _install_fake_zendriver(monkeypatch, tab=_FakeTab("<html>x</html>"))
    backend = ZendriverBackend(env={})
    cookies = [
        BackendCookie(name="t", value="1", domain="example.com", path="/", expires=None, secure=True, http_only=False, samesite="lax"),
    ]
    await backend.render("https://example.com/", cookies=cookies, budget_s=5.0, js_heavy=False)
    browser = holder["browser"]
    assert len(browser.cookies.set_calls) == 1
    assert len(browser.cookies.set_calls[0]) == 1  # one CookieParam built


@pytest.mark.asyncio
async def test_render_error_detail_is_single_line(monkeypatch: pytest.MonkeyPatch) -> None:
    exc = RuntimeError("CDP error: target crashed\n  at Connection.send\n  at Tab.get_content")
    _install_fake_zendriver(monkeypatch, tab=_FakeTab("", content_exc=exc))
    backend = ZendriverBackend(env={})
    page = await backend.render("https://example.com/", cookies=[], budget_s=5.0, js_heavy=False)
    assert page.outcome is RenderOutcome.error
    assert "\n" not in page.detail
    assert page.detail.startswith("RuntimeError")
    assert "Connection.send" not in page.detail


@pytest.mark.asyncio
async def test_render_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_fake_zendriver(monkeypatch, tab=_FakeTab("<html>x</html>", content_sleep=10.0))
    backend = ZendriverBackend(env={})
    page = await backend.render("https://slow.example/", cookies=[], budget_s=0.2, js_heavy=False)
    assert page.outcome is RenderOutcome.timeout
    assert page.js_executed is True


@pytest.mark.asyncio
async def test_render_unavailable_on_launch_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_fake_zendriver(monkeypatch, start_exc=Exception("Failed to connect to browser"))
    backend = ZendriverBackend(env={})
    page = await backend.render("https://example.com/", cookies=[], budget_s=5.0, js_heavy=False)
    assert page.outcome is RenderOutcome.unavailable
    assert "launch failed" in page.detail


@pytest.mark.asyncio
async def test_render_unavailable_when_zendriver_absent(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_fake_zendriver(monkeypatch, import_error=True)
    backend = ZendriverBackend(env={})
    page = await backend.render("https://example.com/", cookies=[], budget_s=5.0, js_heavy=False)
    assert page.outcome is RenderOutcome.unavailable
    assert "not installed" in page.detail


@pytest.mark.asyncio
async def test_browser_stopped_after_render(monkeypatch: pytest.MonkeyPatch) -> None:
    holder = _install_fake_zendriver(monkeypatch, tab=_FakeTab("<html>x</html>"))
    backend = ZendriverBackend(env={})
    await backend.render("https://example.com/", cookies=[], budget_s=5.0, js_heavy=False)
    assert holder["browser"].stopped is True


# --------------------------------------------------------------------- #
# Container launch: binary resolution + startup flags + failure diagnosis
#
# The published image bakes Chromium in under PLAYWRIGHT_BROWSERS_PATH for
# patchright, but zendriver defaults to auto-discovering a SYSTEM Chrome that no
# container has — so the robust rung was dead in every deployed image while
# reporting only zendriver's opaque "Failed to connect to browser".
# --------------------------------------------------------------------- #


def test_resolve_executable_none_without_env() -> None:
    """No hints → None, i.e. defer to zendriver's own discovery (dev machines)."""
    assert _resolve_executable({}) is None


def test_resolve_executable_ignores_the_process_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANY_BROWSER_EXECUTABLE_PATH", "/from/process")
    assert _resolve_executable({}) is None


def test_resolve_executable_prefers_explicit_override(tmp_path) -> None:
    env = {"ANY_BROWSER_EXECUTABLE_PATH": "/custom/chrome", "PLAYWRIGHT_BROWSERS_PATH": str(tmp_path)}
    assert _resolve_executable(env) == "/custom/chrome"


def test_resolve_executable_finds_playwright_chromium(tmp_path) -> None:
    """The published-image layout: <root>/chromium-<build>/chrome-linux64/chrome."""
    binary = tmp_path / "chromium-1223" / "chrome-linux64" / "chrome"
    binary.parent.mkdir(parents=True)
    binary.write_text("#!/bin/sh\n")
    binary.chmod(0o755)
    assert _resolve_executable({"PLAYWRIGHT_BROWSERS_PATH": str(tmp_path)}) == str(binary)


def test_resolve_executable_picks_highest_build(tmp_path) -> None:
    """Two installs in one image → the newer build wins."""
    for build in ("chromium-1100", "chromium-1223"):
        binary = tmp_path / build / "chrome-linux64" / "chrome"
        binary.parent.mkdir(parents=True)
        binary.write_text("#!/bin/sh\n")
        binary.chmod(0o755)
    assert _resolve_executable({"PLAYWRIGHT_BROWSERS_PATH": str(tmp_path)}) == str(tmp_path / "chromium-1223" / "chrome-linux64" / "chrome")


@pytest.mark.asyncio
async def test_render_passes_resolved_binary_and_container_flags(monkeypatch: pytest.MonkeyPatch) -> None:
    """The resolved path and the container startup flags reach zd.Config."""
    holder = _install_fake_zendriver(monkeypatch, tab=_FakeTab("<html>" + ("x " * 200) + "</html>"))
    await ZendriverBackend(env={"ANY_BROWSER_EXECUTABLE_PATH": "/opt/browsers/chrome"}).render(
        "https://example.com/", cookies=[], budget_s=5.0, js_heavy=False
    )
    config = holder["config"]
    assert config.browser_executable_path == "/opt/browsers/chrome"
    # Sandbox is disabled via the attribute — passing "--no-sandbox" to
    # add_argument raises on the real Config, so it must NOT appear there.
    assert config.sandbox is False
    assert "--no-sandbox" not in config.arguments
    assert "--disable-dev-shm-usage" in config.arguments
    assert "--disable-gpu" in config.arguments


@pytest.mark.asyncio
async def test_launch_failure_reports_no_binary_resolved(monkeypatch: pytest.MonkeyPatch) -> None:
    """With nothing resolvable, the detail names the fix — not a connect timeout."""
    _install_fake_zendriver(monkeypatch, start_exc=RuntimeError("Failed to connect to browser"))
    page = await ZendriverBackend(env={}).render("https://example.com/", cookies=[], budget_s=5.0, js_heavy=False)
    assert page.outcome is RenderOutcome.unavailable
    assert "no Chromium resolved" in page.detail
    assert "ANY_BROWSER_EXECUTABLE_PATH" in page.detail


@pytest.mark.asyncio
async def test_launch_failure_reports_missing_resolved_binary(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """A resolved-but-absent binary is named explicitly."""
    missing = tmp_path / "ghost-chrome"
    _install_fake_zendriver(monkeypatch, start_exc=RuntimeError("Failed to connect to browser"))
    page = await ZendriverBackend(env={"ANY_BROWSER_EXECUTABLE_PATH": str(missing)}).render(
        "https://example.com/", cookies=[], budget_s=5.0, js_heavy=False
    )
    assert page.outcome is RenderOutcome.unavailable
    assert "does not exist" in page.detail
    assert str(missing) in page.detail


@pytest.mark.asyncio
async def test_launch_failure_distinguishes_healthy_binary(monkeypatch: pytest.MonkeyPatch) -> None:
    """A binary that runs fine → the failure is the CDP handshake, and the
    detail says so. This is the discrimination that was missing: 'no binary' and
    'binary present, handshake failed' need opposite operator actions."""
    true = shutil.which("true")
    assert true, "no `true` on PATH: this test needs a binary that exits 0"
    env = {"ANY_BROWSER_EXECUTABLE_PATH": true}  # exits 0
    _install_fake_zendriver(monkeypatch, start_exc=RuntimeError("Failed to connect to browser"))
    page = await ZendriverBackend(env=env).render("https://example.com/", cookies=[], budget_s=5.0, js_heavy=False)
    assert page.outcome is RenderOutcome.unavailable
    assert "CDP handshake" in page.detail


@pytest.mark.asyncio
async def test_render_listing_scrolls_to_stable_and_render_does_not(monkeypatch: pytest.MonkeyPatch) -> None:
    from any_browser import zendriver as zd_module  # noqa: PLC0415

    calls: list[str] = []

    async def fake_scroll(tab: object, html: str, *, max_passes: int = 0) -> str:
        calls.append("scroll")
        return html + "<!-- more -->"

    monkeypatch.setattr(zd_module, "_scroll_to_stable_cdp", fake_scroll)
    _install_fake_zendriver(monkeypatch, tab=_FakeTab("<html><body>" + "x" * 5000 + "</body></html>"))
    plain = await ZendriverBackend(env={}).render("https://example.com/", cookies=[], budget_s=5.0, js_heavy=False)
    assert calls == [] and "<!-- more -->" not in plain.html
    listing = await ZendriverBackend(env={}).render_listing("https://example.com/", cookies=[], budget_s=5.0, js_heavy=False)
    assert calls == ["scroll"] and listing.html.endswith("<!-- more -->")
