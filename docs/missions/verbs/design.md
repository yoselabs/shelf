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
- GET carries flat scalars only (verified, section 3: JSON-in-query loses its TypeScript type); a tool with an object or array parameter is POST even when `readOnlyHint` is true, and bigger inputs go POST on the same path.
- One operation per overload.
- Errors: `application/problem+json`; status from the error class's `http_status` (a2effect). MCP `isError` from the same class.
- Conditional writes keep the version argument; conflict answers 409.
- Refused: pure REST, JSON:API, GraphQL, tRPC, protobuf, OpenRPC.

## Decisions
1. Promote now (owner, relayed quote below). a2kay is the field; other projects adopt almost at once, so per-app golden snapshots and a compat policy on the emitted output ship in the first release.
2. Deviation: convention-fixed. An app deviates by a hand-written route registered in the spec, never by a flag. (Default; confirm in ADR.)
3. Descriptions: one per surface (LLM, CLI help, OpenAPI), not one docstring. (Default; confirm in ADR.)
4. Surface-specific features (progress, elicitation, sampling) degrade per call with a typed error. Not "refuse the mount if unmet": `entity_read` and `find` elicit only when `sensitive=restricted`, so a mount refusal would wrongly remove them from HTTP. The unavailable case surfaces as `McpError` (client without the capability) or `RuntimeError` (no session, the HTTP path); verified section 1. Precedent: a2kay `services/consent.py` raises `consent_unavailable` when no elicitation exists. One test, parametrized verb x surface (ticket .10).
5. Spec version header; the UI refuses a mismatch. (Default; confirm in ADR.)
6. `verb-cli`: keep as is. Ticket .9 compared it with FastMCP's generate-cli (verified section 4): nothing is necessary, so the owner's "if necessary" rebuild does not apply.
7. `http_status` per error class in a2effect fixes a2kay `version_conflict` 403 to 409 and `not_found` 400 to 404 at the source and deletes the adapter's status tables.

## Verified (ticket .9, 2026-12-01; FastMCP 3.4.11, a2kay venv; scratch scripts, nothing in the repo or a2kay changed)
Scratch dir: the session scratchpad, `e1`..`e4`. Run lines use `PYTHONDONTWRITEBYTECODE=1 <a2kay venv>/bin/python -I <script>`.

### 1. `ctx.elicit` without elicitation capability: two different failures
Script: a tool that calls `await ctx.elicit("ok?", response_type=str)` inside `try/except BaseException`.
```
$ python -I elicit.py              # fastmcp Client, no elicitation_handler = no capability
no-cap: RAISED mcp.shared.exceptions.McpError: Elicitation not supported  MRO=['McpError','Exception','BaseException','object']
with-cap: got AcceptedElicitation[Any](action='accept', data='yes')
$ python -I uncaught.py            # same, uncaught, raise_on_error=False
is_error: True | text: Error calling tool 'ask': Elicitation not supported
$ python -I direct.py              # no MCP session at all: server.call_tool(...) from a Starlette route
RAISED builtins.RuntimeError: session is not available because the MCP session has not been established yet. Check `context.request_context` for None before accessing this attribute.
```
Answer: a client session without the capability raises `mcp.shared.exceptions.McpError("Elicitation not supported")`; an HTTP projector that calls `server.call_tool` directly (no session, as the a2kay experiment adapter does) gets a bare `RuntimeError` instead. Uncaught, both become an MCP `is_error` result with a text message, not a typed code.
Consequence for decision 4: a degradation test and the HTTP surface must treat both as "elicitation unavailable". Catching only `McpError` misses the HTTP path. The projector should not depend on either message: the app's own check (a2kay `consent_unavailable`) runs first, and the projector maps an uncaught `RuntimeError`/`McpError` from `elicit` to the typed unavailable error only as a backstop.

### 2. `typing.get_overloads` survives `_WIRE.guard`
`guard` uses `functools.wraps`, which copies `__module__` and `__qualname__`, the key `get_overloads` reads from `typing`'s registry.
```
$ python -I ov.py   # synthetic: 2 @overload + impl, ErrorWire.guard, FunctionTool.from_function
raw      : 2
guarded  : 2
__wrapped__ is read: True
tool.fn  : 2 | fn is guard: True
$ PYTHONPATH=src:. python real.py   # a2kay at 05e365e3 (git archive into scratch), every real descriptor, _WIRE.guard + FunctionTool
entity_read    raw=2 guarded=2 tool.fn=2
entity_create  raw=2 guarded=2 tool.fn=2
entity_update  raw=2 guarded=2 tool.fn=2
entity_delete  raw=2 guarded=2 tool.fn=2
graph_query    raw=2 guarded=2 tool.fn=2
(every other verb: raw=0 guarded=0 tool.fn=0)
```
Answer: yes, and `tool.fn` is the guard, so `mcp-http` can read `typing.get_overloads(tool.fn)` directly. Guard stays transparent as long as it uses `functools.wraps`; a wrapper without it would lose them, so the projector test asserts the overload count per tool.

### 3. `openapi-typescript` 7.13.0 with JSON in the query
Spec `spec.yaml`: one GET with each encoding; `npx openapi-typescript spec.yaml -o api.d.ts`.
```
filter_content?: string;      # content: application/json, schema $ref Filter   -> object type LOST
kinds_content: string;        # content: application/json, array of string      -> LOST
filter_schema?: components["schemas"]["Filter"];   # schema form (form/explode)  -> typed
kinds_schema?: string[];
$ tsc --strict use.ts   (passing real objects to the content-form params)
use.ts(5,14): error TS2322: Type '{ status: string; }' is not assignable to type 'string'.
$ tsx use2.ts           (openapi-fetch 0.17 at runtime)
GET /v1/find?text=a&filter_content={"status":"open"}&kinds_content=["a","b"]&filter_schema[status]=open&kinds_schema=a&kinds_schema=b
$ tsx use.ts            (nested object with an array inside, schema form)
Error: Deeply-nested arrays/objects aren't supported. Provide your own `querySerializer()`
```
Flat scalars (string, integer, boolean, enum) generate exact types (`kind?: "a" | "b"`).
Answer: JSON-in-query loses its type (`string`) in the OpenAPI-correct `content` form; the typed schema form is serialized as `filter[status]=open` (not a form value, the server would have to parse brackets) and throws on nesting. The mitigation in the design stands and is now required: GET carries flat scalars only; any verb with an object or array parameter is POST, even when `readOnlyHint` is true. (Update to the mapping below.)

### 4. FastMCP `generate-cli` against `verb-cli`
`fastmcp generate-cli server.py cli.py` on one read tool (str, Literal, int, bool, pydantic model, list) and one write tool (dict).
```
✓ Wrote cli.py with 2 tool command(s)     # 215 lines + SKILL.md; imports cyclopts, rich, fastmcp
CLIENT_SPEC = StdioTransport(command='fastmcp', args=['run', '<absolute path to server.py>', '--no-banner'])
$ python cli.py call-tool find --text hi --kind zzz --dry-run     # 3.2 s: starts a server process per call
  kind: Input should be 'a' or 'b'                                # the server's pydantic check; --help shows `--kind STR`, no choices
$ python cli.py call-tool find --text hi --filter notjson
json.decoder.JSONDecodeError: Expecting value ...                 # traceback
$ python cli.py call-tool find --help                             # --filter / --kinds help is the raw JSON-Schema dump
```
`verb-cli` on the same signature (`vc.flags_of` + `to_argparse`): `--filter  JSON object`, `--kinds  JSON array`, bad JSON gives `FlagJsonError: --filter: invalid JSON (...)` naming the flag, a valid object is validated into the model, the call is in process.
Answer: generate-cli is a demo-grade script, not a replacement: one subprocess per call (3 s), a hard-coded server path and `fastmcp` on PATH, no help tree to test, no shared parameters or endpoints, schema dumps as help, tracebacks on bad input, two new runtime deps. Nothing in `verb-cli` is necessary to change for this design: `mcp-http` needs no CLI surface. One non-necessary gap seen: `flags_of` makes a `Literal` one JSON flag (documented rule), so `--kind a` needs `--kind '"a"'`; the verbs layer has `choices`. Left as is.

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
