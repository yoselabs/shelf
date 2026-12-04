# asgi-gate — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(the ledger carries that). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

## 0.2.0

- BREAKING: renamed `asgi-token-gate` to `asgi-gate` (it now gates the Host as well as tokens): distribution `asgi-gate`, import `asgi_gate`, tags `asgi-gate-v*` (the `asgi-token-gate-v*` tags stay as history); no API change to the token gates. Consumer: `asgi-token-gate>=0.1` ⇒ `asgi-gate>=0.2`, `from asgi_token_gate import X` ⇒ `from asgi_gate import X`
- added: `HostGate(app, hosts, *, deny_message="forbidden_host")` (403 JSON unless the whole `Host` header, port included, is in `hosts`; non-HTTP passes through), `local_hosts(host: IPv4Address | IPv6Address, port) -> frozenset[str]` (`127.0.0.1:p`, `localhost:p`, literal`:p`)
