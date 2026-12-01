# mcp-http: FastMCP stays the registry, one package projects it to HTTP (path E)

Status: draft (bead shelf-lb7t.8). Rewritten 2026-12-01 on the owner's relayed word "yes, tell the shelf session to rewrite the epic" after a Fable second opinion that ranked the paths and recommended E. Supersedes the earlier `verbs` / `verbs-mcp` / `verbs-http` split (tickets .1 and .2 closed).

## Why E
The owner worried about bridge-code volume (a2kit "went crazy") and capability layers. A neutral `verbs` core plus a bridge per surface is a second registry on top of FastMCP's. E uses FastMCP's own decorators and annotations as the registry and adds only the missing projector.

## Package
| package | does | size |
|---|---|---|
| `mcp-http` (new, promoted now) | built FastMCP server -> OpenAPI 3.1 + Starlette routes | ~400 src lines (budget; over it means a missing boundary) |
| `a2effect` (existing) | gains `http_status` per error class | small |
| `verb-cli` (existing) | kept as is, unless the open check below finds a need | none |

Not built: `verbs` core, `verbs-mcp`, any capability context.

## Mapping (no per-verb work)
- Reads `tool.fn` (return annotation, `typing.get_overloads`), `tool.annotations`, `tool.parameters`. a2kay sets `output_schema=None`.
- `readOnlyHint` true: `GET /v1/<tool>?args`, `ETag`, 304, `Cache-Control: private, no-cache`. ETag comes from an app callback (a2kay needs a2kay-gail, a vault revision counter).
- Everything else: `POST /v1/<tool>`, JSON body. No PUT, PATCH, DELETE, no resource paths.
- GET carries flat scalars only; bigger inputs go POST on the same path.
- One operation per overload.
- Errors: `application/problem+json`; status from the error class's `http_status` (a2effect). MCP `isError` from the same class.
- Conditional writes keep the version argument; conflict answers 409.
- Refused: pure REST, JSON:API, GraphQL, tRPC, protobuf, OpenRPC.

## Decisions
1. Promote now (owner, relayed quote below). a2kay is the field; other projects adopt almost at once, so per-app golden snapshots and a compat policy on the emitted output ship in the first release.
2. Deviation: convention-fixed. An app deviates by a hand-written route registered in the spec, never by a flag. (Default; confirm in ADR.)
3. Descriptions: one per surface (LLM, CLI help, OpenAPI), not one docstring. (Default; confirm in ADR.)
4. Surface-specific features (progress, elicitation, sampling) degrade per call with a typed error. Not "refuse the mount if unmet": `entity_read` and `find` elicit only when `sensitive=restricted`, so a mount refusal would wrongly remove them from HTTP. Precedent: a2kay `services/consent.py` raises `consent_unavailable` when no elicitation exists. One test, parametrized verb x surface (ticket .10).
5. Spec version header; the UI refuses a mismatch. (Default; confirm in ADR.)
6. `verb-cli`: keep as is. Fable advises against the from-scratch rebuild; the owner allowed it only "if necessary". Ticket .9 decides whether anything is necessary.
7. `http_status` per error class in a2effect fixes a2kay `version_conflict` 403 to 409 and `not_found` 400 to 404 at the source and deletes the adapter's status tables.

## Unverified (ticket .9, each answered here with a run command and its output)
- What `ctx.elicit` raises when the client has no elicitation capability.
- Whether `typing.get_overloads` survive FastMCP's `_WIRE.guard`.
- `openapi-typescript` with JSON-in-query params. Mitigation already in the design: GET takes flat scalars only.
- Quality of the CLI that FastMCP's generate-cli produces, against verb-cli.

## Risks
- The ETag needs the cheap revision counter (a2kay-gail); a stale-304 test per write verb (ticket .6).
- Query encoding: argument order must not change the URL (cache key); round-trip test per read op (ticket .5).
- The a2kay adapter imports 5 private names from `a2kay.mcp.server`; adoption (ticket .7) removes them.
- Pitfall of success: a second app with another error, auth or pagination convention turns the package into a framework. Rule: convention-fixed (decision 2).

## Tests (applicable GOOD list)
Typed input and return per network verb; per-app golden snapshots (routes, tools, commands); deterministic spec; no undiscriminated anyOf; spec lint; breaking-change differ; samples validate; mutation test fails tsc; parity across surfaces; default-deny auth test enumerates routes and asserts 401; writes reject cross-origin.

## Success measure
Deleting a2kay's own bridge code (owner, relayed 2026-12-01: "wiping out what we had in A to K as much as possible"). Ticket .11 inventories the deletions with lines before and after; .7 is accepted only on a net line-count reduction. Independent tickets run in parallel sessions as soon as their dependencies allow.

## Tickets
.8 this note and ADR; .9 verify the unknowns; .3 `mcp-http`; .4 a2effect `http_status`; .5 query round-trip test; .6 stale-304 test; .10 degradation test; .11 a2kay deletion inventory; .7 a2kay adopts (net line reduction). Order: .8, .9, then .3/.4/.5/.10 together, then .6/.7.

## Owner decision, 2026-12-01 (relayed by A2K/Sol)
"Essentially, we will do everything so A to K will succeed for now. And then we'll adopt it in a few other projects almost straight away. So promote those things straight away. And don't seek for any shortcuts. Do all those things properly. If necessary, remove everything from verb-cli and start from scratch if necessary."
