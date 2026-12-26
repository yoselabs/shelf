from __future__ import annotations

import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import TYPE_CHECKING, override

import pytest
from any_browser import PlaywrightBackend, RenderedPage, RenderOutcome, ZendriverBackend, patchright_launcher

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.browser


def _require_browser() -> bool:
    return os.environ.get("SHELF_REQUIRE_BROWSER", "").strip().lower() in ("1", "true", "yes")


def browser_unavailable_policy(reason: str, *, required: bool) -> None:
    if required:
        pytest.fail(f"SHELF_REQUIRE_BROWSER is set but the engine did not launch: {reason}")
    pytest.skip(reason)


def _browser_unavailable(reason: str) -> None:
    browser_unavailable_policy(reason, required=_require_browser())


_JS_PAGE = """<!doctype html>
<html><head><title>Browser Smoke</title></head>
<body>
<div id="app">loading…</div>
<script>
  document.getElementById('app').innerHTML =
    '<article><h1>Browser Smoke OK</h1>' +
    '<p>' + 'The browser rendered this paragraph after executing JavaScript. '.repeat(8) + '</p>' +
    '</article>';
</script>
</body></html>"""


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = _JS_PAGE.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    @override
    def log_message(self, format: str, *args: object) -> None:
        return


@pytest.fixture
def js_fixture_url() -> Iterator[str]:
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address  # pyrefly: ignore[bad-unpacking]
    try:
        yield f"http://{host}:{port}/"
    finally:
        server.shutdown()
        thread.join(timeout=5)


def _assert_rendered_js(page: RenderedPage) -> None:
    assert page.outcome is RenderOutcome.ok, page.detail
    assert page.js_executed is True
    assert "Browser Smoke OK" in page.html


async def test_patchright_playwright_family_executes_js(js_fixture_url: str) -> None:
    try:
        import patchright.async_api  # noqa: F401, PLC0415
    except ImportError as exc:
        _browser_unavailable(f"patchright not installed: {exc}")

    backend = PlaywrightBackend(patchright_launcher, name="patchright")
    try:
        await backend._ensure()
    except Exception as exc:  # noqa: BLE001
        await backend.close()
        _browser_unavailable(f"patchright Chromium unavailable: {exc!r}")
    try:
        page = await backend.render(js_fixture_url, cookies=[], budget_s=20.0, js_heavy=True)
        _assert_rendered_js(page)
    finally:
        await backend.close()


async def test_zendriver_cdp_family_executes_js(js_fixture_url: str) -> None:
    try:
        import zendriver  # noqa: F401, PLC0415
    except ImportError as exc:
        _browser_unavailable(f"zendriver not installed: {exc}")

    backend = ZendriverBackend(name="zendriver", env=os.environ)
    page = await backend.render(js_fixture_url, cookies=[], budget_s=20.0, js_heavy=True)
    if page.outcome is RenderOutcome.unavailable:
        _browser_unavailable(f"zendriver Chromium unavailable: {page.detail}")
    _assert_rendered_js(page)
