# verbs — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(the ledger carries that). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

## 0.1.0

- new: package born as `mcp-http` 0.1.2 (git mv, behaviour unchanged): `await mount(server, *, etag=None, errors=None, title="API", version="0") -> Starlette`, `await document(...)`, `MAX_QUERY`, `PROBLEM`, `ElicitationUnavailableError`; testing helpers `testing_query`, `testing_stale304`, `testing_degradation`
- new: `App(name, *, version, instructions=None)` with `.registry` (the one FastMCP), `.add(fn, *, group=None)`, `.include(owner, *, group=None)`, `await .tools(surface=None)`, `await .server()`; `read(*, open_world, name, title, description, surfaces)`, `write(*, destructive, idempotent, open_world, ...)`; `require_declared(server)`; `UndeclaredToolError`; `Surface`
- `mount` and `document` now raise `UndeclaredToolError` for a tool missing any of the four hints (was: accepted); `import verbs` imports neither fastmcp nor starlette
- import name `mcp_http` -> `verbs`; distribution `mcp-http` -> `verbs`; history below is mcp-http's

## mcp-http history (0.1.2)

- Overload narrowing matches a parameter to its schema property by wire name (`type_` is `type`): a wire-aliased param is no longer dropped from an overloaded tool
- A tool with nothing to return as text answers `[]` when it returns a list (null otherwise), never `{"text": []}`

## 0.1.1

- Test helpers `testing_query`, `testing_stale304`, `testing_degradation` (per-call degradation, stale-304 after a write, GET query round-trip); the shared assertion lives in `_check.require`

## 0.1.0

- new: `await mount(server, *, etag=None, errors=None, title="API", version="0") -> Starlette`; `await document(server, ...) -> bytes`; `MAX_QUERY`; `PROBLEM`; `ElicitationUnavailableError`
- routes: `GET /openapi.json`; `/v1/<tool>` or `/v1/<tool>_<n>` per overload; flat-scalar read-only tool  ⇒  `GET` (+ `POST` for a big input), else `POST`
- failure  ⇒  `application/problem+json` of the a2effect envelope, status from the class's `http_status`

## unreleased

- new: `mcp_http.testing_stale304.assert_writes_invalidate_reads(server, *, etag, reads, writes)`; extra `testing` (httpx)
