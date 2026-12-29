# asgi-gate — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(the ledger carries that). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

## Unreleased

- Unreleased: typing declarations ⇒ Python 3.12 annotations; generic subscriptions, call arguments and results unchanged.

## 0.5.0

- added (no existing call changes; `asgi-gate>=0.4` ⇒ `>=0.5` only to use it): `BrowserGuard(..., link_match: Callable[[str], bool] | None = None)`: a cross-site `GET`/`HEAD` `navigate` is also allowed to a path `link_match(path)` accepts, beside `link_paths` and `link_prefixes` (for routes no prefix can say: a single-page app's routes but not its files). Consumer: `link_prefixes=("/ui/",)` loosened to files ⇒ `link_match=is_page_route`

## 0.4.0

- added (no existing call changes; `asgi-gate>=0.3` ⇒ `>=0.4` only to use it): `ResponseOnceMiddleware(app)`: after a first `http.response.start`, a second `http.response.start` and its body are dropped, and a `ClosedResourceError` (matched by class name through the MRO, no anyio import) raised after the first response is swallowed; before any response, or any other error, it propagates; non-HTTP passes through. Replaces a hand-written copy: `from a2kay.transport.response_once import ResponseOnceMiddleware` ⇒ `from asgi_gate import ResponseOnceMiddleware`

## 0.3.0

- added (no existing call changes; `asgi-gate>=0.2` ⇒ `>=0.3` only to use it): `BrowserGuard(app, allowed_hosts=(), *, link_paths=(), link_prefixes=())`: Host not loopback / bound non-wildcard address / `allowed_hosts` fnmatch name (port ignored) ⇒ `421` text; `Origin` not own origin, loopback↔loopback or `https://<allowed host>` ⇒ `403`; `Sec-Fetch-Site: cross-site` ⇒ `403` unless `GET`/`HEAD` + `Sec-Fetch-Mode: navigate` to a `link_paths` path or `link_prefixes` prefix; non-HTTP passes through. Replaces a hand-written guard over fastmcp's `HostOriginGuardMiddleware`: `BrowserGuard(app, hosts)` ⇒ `BrowserGuard(app, hosts, link_paths=..., link_prefixes=...)` (links were hard-coded before)

## 0.2.0

- BREAKING: renamed `asgi-token-gate` to `asgi-gate` (it now gates the Host as well as tokens): distribution `asgi-gate`, import `asgi_gate`, tags `asgi-gate-v*` (the `asgi-token-gate-v*` tags stay as history); no API change to the token gates. Consumer: `asgi-token-gate>=0.1` ⇒ `asgi-gate>=0.2`, `from asgi_token_gate import X` ⇒ `from asgi_gate import X`
- added: `HostGate(app, hosts, *, deny_message="forbidden_host")` (403 JSON unless the whole `Host` header, port included, is in `hosts`; non-HTTP passes through), `local_hosts(host: IPv4Address | IPv6Address, port) -> frozenset[str]` (`127.0.0.1:p`, `localhost:p`, literal`:p`)
