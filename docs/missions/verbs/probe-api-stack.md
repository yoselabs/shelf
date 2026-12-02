# Probe: FastAPI or ecosystem pieces for `verbs.api()`

Date 2026-12-02. Read-only probe; code read: `_api.py`, `_routes.py`, `_ops.py`, `_spec.py`, `_problem.py`, `_app.py` `api()`, `asgi-token-gate`.

## Verdict

- FastAPI: refuse. It would be a second schema/routing layer on top of FastMCP's, and it fights the 4 behaviours verbs exists for (ETag/304, overloads, problem+json, one error taxonomy).
- Ecosystem middleware: refuse all for now. No maintained, fitting ETag, same-origin or OpenAPI piece exists; the hand code is ~120 lines in `_routes.py` plus ~75 in `_spec.py`.
- Keep Starlette hand-built, and spend the effort on extension points (list in C): the owner's "nothing hard-coded" is the real gap, not the stack.

## A. FastAPI

Measured in scratchpad `/private/tmp/claude-501/spike/spike.py` (fastapi 0.165.0, starlette 1.10.0, pydantic 2.14.4; fastmcp latest).

| Aspect | Result |
|---|---|
| Import cost | `import fastapi` after fastmcp is loaded adds ~0.34 s cumulative (`-X importtime`; cold first run measured 3.7 s, noisy). Starlette alone ~0.9 s cold. fastmcp itself ~6 s cold. Marginal cost real but small beside fastmcp. |
| New deps | `fastapi`, `annotated-doc` (plus starlette/pydantic already there). Light. License MIT. |
| "No fastmcp/starlette at `import verbs`" | Not broken: `api()` already imports lazily; FastAPI would sit behind the same lazy import. Not a blocker. |
| Schemas from pydantic signatures | Useless here. Tools are `FunctionTool`s with `tool.parameters` (JSON Schema, already final). To use it I had to hand-inject `openapi_extra={"requestBody": ...}` per route. That is the same work as `_spec.py` request bodies, minus control. |
| Reply schemas | With a generic handler, 200 schema came out `{}`. Needs `response_model` per op from `op.returns`: dynamic, and FastAPI re-validates/serializes replies (extra cost, can alter output). |
| Overloads (`name`, `name_2`) | No FastAPI concept. Still hand-derived by `_ops.py`; FastAPI only receives the result. |
| Handler introspection trap | My closure default `_t=t` leaked into the spec as a query parameter `_t`. FastAPI inspects handler signatures; programmatic generic handlers need `functools` or class tricks. |
| Error shape | Out of the box adds a `422` + `HTTPValidationError` component to every operation, and its own validation-error JSON. Would need `exception_handlers` for `RequestValidationError`, 404, 405 (my spike: GET on POST-only route returned 405 `application/json`, not problem+json) and removal of the 422 from the spec (`responses=` override per route). All of which `_problem.py` already does. |
| ETag/304, `Cache-Control` | FastAPI gives nothing. `fastapi-etag` (0.4.0, last release 2021-06-23) is dead. Same handler code as today. |
| Dependency injection | No consumer need: the only "dependency" is the caller's ASGI auth wrapper. |
| Security schemes | Real gain: `securitySchemes` plus a per-route `security` list, declared by `HTTPBearer`/`APIKeyHeader` objects. But that is ~10 lines in `_spec.py` (a parameter, see C), and verbs' gate is an ASGI wrapper that FastAPI's schemes would only document, not enforce. |
| Lines saved | Zero measured. The spike (generic handler + `openapi_extra` injection) was ~25 lines and delivered less than `_spec.py` (75). Estimate: FastAPI would add code, not remove it. |
| Bonus | Swagger/ReDoc UI at `/docs` (mountable without FastAPI via a static HTML). |

Could verbs build a FastAPI app programmatically from the registry cleanly? Technically yes (spike works for POST). Cleanly, no: every FastAPI feature is bypassed (`openapi_extra`, custom handlers, custom exception handlers), leaving a heavier ASGI router. Verdict refuse: FastAPI earns its keep when Python signatures are the source of truth. Here a FastMCP JSON Schema is.

Lone possible win: `app.openapi()` hoisting `$defs` into components. `_spec.py::_add` does that in 8 lines and fails loudly on a name clash.

## B. Ecosystem pieces

Maintenance checked on PyPI 2026-12-02; "unverified" = not read beyond metadata.

| Need | Candidate | State | Verdict, reason |
|---|---|---|---|
| ETag/304 | `fastapi-etag` 0.4.0 | last release 2021-06-23, FastAPI-only | refuse: dead, wrong framework |
| ETag/304 | Starlette generic conditional middleware | none found; Starlette itself has no ETag middleware except in `FileResponse`/`StaticFiles` | refuse: nothing to adopt. The hash must come from the revision counter (`etag()` hook), and 304 must be decided before the tool runs. Middleware on response bytes would run the tool first, so it breaks the point. |
| CORS | `starlette.middleware.cors.CORSMiddleware` (built in) | maintained with starlette 1.10.0, BSD | do, as caller-supplied middleware (not a default). Cross-origin read allow-listing. It does not do the same-origin write check. |
| Same-origin check on POST | `asgi-csrf` 0.11 (Apache-2.0, 2024-11-15); `starlette-csrf` 3.0.0 (2023-06-27) | both cookie/token double-submit, stale | refuse: cookie-token design, not an Origin/Host comparison; our check is 3 lines. |
| Request id / trace id | `asgi-correlation-id` 5.0.1 (MIT, 2026-06-09) | maintained | do, as an app-side middleware via the hook. Not a default; verbs adds no trace logic. `starlette-context` 0.5.1 (MIT, 2026-02): untested, redundant. |
| Rate limiting | `slowapi` 0.1.10 (MIT, 2026-06-13), `limits` 5.8.0 (MIT) | maintained; slowapi is decorator-per-route, built for FastAPI/Flask | refuse as built-in; app adds it as middleware (verdict: untested). Token-gated single-owner API; no need. |
| problem+json | `starlette-problem` 0.13.5 (Apache-2.0, 2026-02-10); `fastapi-problem-details` 0.1.5 (MIT, 2026-08) | maintained | refuse: shelf has its own typed envelope (`a2effect.ErrorEnvelope`, `AppError.http_status`). A second error model would fork the wire format. `problem()` is 1 line. |
| Security headers | `secure` 2.0.2 (MIT, 2026-11-19) | maintained | untested; app-side middleware. |
| OpenAPI helper | `starlette.schemas.SchemaGenerator` (built in) | OpenAPI 3.0 from route docstrings | refuse: 3.0, YAML in docstrings; we need 3.1 from JSON Schema. |
| OpenAPI helper | `apispec` 6.10.1 (MIT, 2026-11-04) | maintained; marshmallow-centric, 3.1 support partial (unverified) | refuse: wants its own schema plugins; input is already JSON Schema. |
| `starlette-schema`, `asgi-etag`, `starlette-cors` | name not found on PyPI | n/a | not real packages (checked). |

## C. Recommendation and extension points

Keep Starlette hand-built. Do not add FastAPI or any of the above to verbs' dependencies. Let apps layer ecosystem middleware around what `api()` returns (it already returns an ASGI app).

Hard-coded today, to make parameters or hooks (all additive on `App.api()` / `mount()`):

| Hook | Replaces | Today |
|---|---|---|
| `middleware: Sequence[starlette.middleware.Middleware]` (outermost-first, wrapping inside `auth`) | request-id, CORS, rate limit, secure headers | none; `auth` is the only wrapper |
| `extra_routes: Sequence[BaseRoute]` | health, `/docs`, metrics | none; only `/openapi.json` + `/v1/*` |
| `prefix: str = "/v1"`, `spec_path: str = "/openapi.json"` | literals in `_routes.py`, `_api.py`, `_spec.py` | hard-coded |
| `max_query: int = 2048`, `cache_control: str`, `same_origin: Callable[[Request], bool] \| None` (None = off, or an allowed-origins set) | `MAX_QUERY`, `CACHE_CONTROL`, `_same_origin` | module constants |
| `etag_key: Callable[[str, Request], str]` | `_etag` (sorted query + path hash via `digest_text`) | fixed |
| `security_schemes: Mapping[str, dict]` + `security: list[dict]` (document-level), per-operation override | `build()` emits none; spec says nothing about the token gate | missing; add to `build()` |
| `spec_extra: Callable[[dict], dict]` (post-process document: servers, contact, license, `x-` fields) | `build()` fixed `info` | title/version only |
| `operation_overrides: Mapping[str, dict]` (per op id: merge into OpenAPI operation, force `method="POST"`, `get=False`, extra response headers) | `Operation.get` rule is the only switch | no per-op override |
| `errors` (exists), plus `problem_type_base: str` for the RFC 9457 `type` URI, and `classify: Callable[[BaseException], AppError]` fallback | `classify()` fixed | partial |
| `reply: Callable[[Operation, Any], Response]` or `serialize` | `JSONResponse(payload)` | fixed |
| `on_call: Callable` (before/after each tool call, request in scope) | audit, metrics, user-identity into tool context | none |

Priority: `middleware`, `security_schemes`, `operation_overrides`, `spec_extra`, `prefix`, `extra_routes` first (second apps need them); the numeric constants second.

Caveats: `Starlette` instance is already returned, so `app.add_middleware` is possible but not through the typed `auth` wrapper order; hence the `middleware` parameter. Unverified: whether fastmcp's own HTTP mounting could be reused (not tested); FastAPI behaviour with `response_model` from dynamic `op.returns` (not spiked). Spike path: `/private/tmp/claude-501/spike/spike.py` (scratchpad, not in repo).
