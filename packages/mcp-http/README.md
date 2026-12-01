# mcp-http

**Stop hand-writing the HTTP layer over your FastMCP tools.** One call turns a built FastMCP server into an OpenAPI 3.1
document and Starlette routes; the tools stay the only registry.

```python
import mcp_http

app = await mcp_http.mount(server, etag=lambda: str(vault.revision), errors=a2effect.codes(AppError))
spec_bytes = await mcp_http.document(server, title="my app", version="1")   # the same bytes as GET /openapi.json
```

Default view: `GET /openapi.json` and one `/v1/<operation>` route per tool; a read-only flat-scalar tool is a cacheable `GET`.

Opt-ins: `etag` (a revision callback, turns on `ETag` and 304), `errors` (code to class, for a tool whose own guard returns an envelope), `title`, `version`.

## Rules

- A tool with `readOnlyHint` and only flat scalar parameters (string, integer, number, boolean, enum, each optional or not) is
  `GET /v1/<tool>?arg=...`; every other tool is `POST /v1/<tool>` with a JSON object. A read-only tool with an object or array
  parameter is a POST: JSON in a query string loses its TypeScript type.
- A flat read also answers `POST` on the same path for an input over `MAX_QUERY` characters (a longer query is `414`).
- One operation per `typing.get_overloads(tool.fn)` overload: the first is `<tool>`, then `<tool>_2`, `<tool>_3`, each with its own
  parameters and reply type. A wrapper around `tool.fn` must use `functools.wraps` or the overloads are lost.
- `ETag` is a hash of the revision from your callback and the request, arguments in name order. `If-None-Match` equal to it answers
  `304` before any tool runs. Every `GET` answer says `Cache-Control: private, no-cache`.
- A failure is `application/problem+json` carrying the a2effect envelope; the status is the raised class's `http_status`. Bad
  arguments are `400`, an unknown route `404`, anything untyped `500` with no detail.
- `ctx.elicit` has no one to ask over HTTP: `RuntimeError` (no session) and `McpError` (no capability) both become
  `501 elicitation_unavailable`. A backstop: check in the app first and raise your own typed error.
- A `POST` with an `Origin` whose host is not the request's host is `403 cross_origin`. Authentication is not here: put your token
  gate in front of the app (`app.routes` lists every route, the spec route included).
- The document is byte-deterministic (sorted keys); two different schemas under one name raise `ValueError`.

A tool needs a return annotation (`TypeError` otherwise). No consumer app is imported; no FastMCP replacement.
