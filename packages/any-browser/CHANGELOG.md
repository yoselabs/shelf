# any-browser — changelog

AI-facing only: one line per contract-shape change, arrow notation.

- Unreleased: typing declarations ⇒ Python 3.12 annotations; generic subscriptions, call arguments and results unchanged.

- 0.5.0: breaking (types only)  ⇒  `patchright_launcher()`, `camoufox_launcher()` `Any` ⇒ `BrowserLauncher`; `PlaywrightBackend.acquire` yields `Any` ⇒ `DriverPage`
- 0.3.0: breaking  ⇒  `BrowserBackend.render(url, *, cookies, budget_s, js_heavy, scroll_to_stable=False)` loses `scroll_to_stable`; new `BrowserBackend.render_listing(url, *, cookies, budget_s, js_heavy)` (the old `scroll_to_stable=True`: scroll until the HTML stops growing); on `PlaywrightBackend` and `ZendriverBackend`; a Backend implementation must add `render_listing`
- 0.2.0: `ZendriverBackend(*, name="zendriver", page_budget_s=30)`  ⇒  `ZendriverBackend(*, env, name="zendriver", page_budget_s=30)` (`env` required): `ANY_BROWSER_EXECUTABLE_PATH` and `PLAYWRIGHT_BROWSERS_PATH` are read from it, not from `os.environ`

- 0.4.0: BREAKING  ⇒  engine cleanups (page, context, browser, launch CM, stderr pipe) go through `async_scope.cleanup`/`cleanup_sync` (each attempted, bounded 10 s, failures raised: one unchanged, several as ExceptionGroup) instead of `suppress(Exception)`; a failing `page.on("response")` or CDP `network.enable` now fails the render; new dependency `async-scope>=0.4.0`  ⇐  v0.3.0 hid every close failure
