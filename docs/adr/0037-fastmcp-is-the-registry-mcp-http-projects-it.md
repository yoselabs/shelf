---
id: "0037"
title: FastMCP is the verb registry; mcp-http projects it to HTTP
statement: A verb is a FastMCP tool; no neutral verbs core or per-surface bridges. One package, mcp-http, turns a built server into OpenAPI 3.1 and Starlette routes; a2effect carries http_status.
concerns: [packaging, workflow]
status: accepted
decided_by: owner
updated: 2026-12-02
expires: 2027-06-02
distilled_into: N/A — self-enforcing via the mcp-http golden-snapshot, determinism and degradation tests (shelf-lb7t)
---

# 0037 — FastMCP is the registry; one package projects it to HTTP

## Decision

**A verb is a FastMCP tool** (its decorators, `readOnlyHint` and other annotations, overloads). The shelf
adds no second registry. **`mcp-http`** (about 400 source lines) takes a built FastMCP server and emits
OpenAPI 3.1 plus Starlette routes. **`a2effect`** carries `http_status` on each error class.
`verb-cli` stays as it is. Promoted now (owner, 2026-12-01): a2kay is the first field, other projects
adopt almost at once. Success measure: a2kay deletes its own bridge code (inventory:
`docs/missions/verbs/deletions.md`).

Mapping, with no per-verb work:
- Tool with `readOnlyHint` and flat scalar parameters: `GET /v1/<tool>`, `ETag` from an app callback,
  304, `Cache-Control: private, no-cache`.
- Everything else, including a read-only tool with an object or array parameter: `POST` JSON.
  `openapi-typescript` loses the type of JSON in a query value, so such a verb never goes GET.
- One operation per `typing.get_overloads(tool.fn)` overload (they survive `_WIRE.guard`).
- Errors: `application/problem+json`, status from the error class; MCP `isError` from the same class.
- A surface that lacks a feature (elicitation) degrades **per call** with a typed error; the mount is
  never refused. The projector catches `McpError` and `RuntimeError` from `ctx.elicit` as a backstop.

Rules:
- **Convention-fixed.** An app deviates by a hand-written route registered in the spec, never by a flag
  (otherwise a second app turns the package into a framework).
- **One description per surface** (LLM, CLI help, OpenAPI), not one docstring.
- **Spec version header**; the UI refuses a mismatch.
- Never import an app (`a2kay`) from the package; no capability context.

## Rejected

- **`verbs` core plus `verbs-mcp` and `verbs-http` bridges:** a second registry on top of FastMCP's;
  more bridge code than it removes (owner's worry about a2kit). Tickets shelf-lb7t.1 and .2 closed.
- **Rebuilding `verb-cli` from scratch:** FastMCP `generate-cli` starts a server per call (3.2 s) and
  shows no choices; `verb-cli` already does what a2kay needs. Owner allowed a rebuild only if necessary.
- **Refusing a mount when a feature is unmet:** `entity_read` and `find` elicit only for
  `sensitive=restricted`, so refusal would wrongly remove them from HTTP.
- **Pure REST, JSON:API, GraphQL, tRPC, protobuf, OpenRPC:** no resource modelling wanted.

## Risk, accepted

- ETag needs a cheap revision counter (a2kay-gail); a stale-304 test per write verb guards it.
- Argument order must not change a GET URL (cache key); a round-trip test per read op guards it.
- The a2kay deletion numbers are estimates until adoption (shelf-lb7t.7).

## History

- 2026-12-02: decided (owner relayed through A2K/Sol 2026-12-01, "rewrite the epic" around this path after a
  Fable second opinion; "promote straight away", "no shortcuts"). Design: `docs/missions/verbs/design.md`.
  Expires 2027-06-02: re-justify once a second app has adopted it.
