# verbs 0.3.0: every gap, one design each

Sources: `probe-a2kay.md`, `probe-a2web.md`, `probe-api-stack.md`, the a2kay session's list (A–K), `probe-ogy.md` (summarised in rows O1 to O7 and below).
Rule: a gap is closed by a generic mechanism in `verbs` / `verb-cli`, never by a constant for one app. Where an app's own policy differs (text of an error, exit codes, cache rules), `verbs` takes the policy as a parameter and ships a default.
Not built here, with the trigger that builds it: see "Deferred" at the end.

## Design principles that decide every row

| principle | consequence |
|---|---|
| One registry (FastMCP), one declaration per verb | a verb's per-surface facts (cache, group, surfaces) are declared on the verb, not in an `App` argument keyed by name |
| Policy is a parameter, mechanism is the package | `App(wire=ErrorWire(...))` carries trace id, logger, defect text, error text; `CliHooks` carries render, exit codes, call |
| A public hook beats a private import | every piece an app had to import from `verbs._x` is exported or reachable from `App` |
| Surfaces are an open set; the three built-ins have projections | an app may name a fourth (`spoke`) and read it with `App.tools(surface=)` |
| Refuse at build, not at run | unknown surface, ungrouped tool, undeclared hints all fail in `tools()` |

## Gap → design

| # | gap | design (what is built) |
|---|---|---|
| A1 | no FastMCP `lifespan`, no `auth` (a2kay 1, a2web 4) | `await app.server(**fastmcp_kwargs)`: any `FastMCP(...)` keyword (`lifespan`, `auth`, `middleware`) passes through; `app.server()` stays the one builder |
| A2 | no trace-id or logger hook on the error wire (a2kay 2) | `App(wire=ErrorWire(...))`: the wire the app uses for server, API guard and CLI; `app.wire` is public. Default `ErrorWire(UnexpectedDefect)` |
| A3 | defect text policy, error text, defect logger (a2web 6) | `ErrorWire(defect_message=(exc, trace_id)->str, text=, logger=)`; default hides the exception text (`internal error; trace_id=...`) |
| A4 | typed error raised by a middleware is not rendered (a2web 5) | `app.wire.result(exc)` is public; `ErrorMiddleware(wire)` renders any `Exception` of `on_call_tool` through it; `app.server()` installs it first |
| A5 | unknown tool lists no names (a2kay 3) | `UnknownToolMiddleware` built in: answers `unknown_tool` (kind `input`) with `details.tools` and a hint naming the closest tool names |
| A6 | unknown argument has no "it takes" list, no details (a2kay 4, N4) | `ArgumentFault.takes` (read from the live tool); message `...; it takes a, b`; `details={tool, argument, takes}` on unknown and on invalid arguments; `hint_for(tool, argument)` consulted for both |
| A7 | `shape` cannot drop a parameter (a2kay 5) | `verbs.drop_params(tool, *names)`: rebuilds the tool from its function with those parameters removed from signature and schema, so a call that sends one is refused as an unknown argument |
| A8 | `shape` cannot drop a verb (N11) | `shape` may return `None` |
| A9 | tags leak into the MCP list (N2) | `server()` clears `group:`, `surface:` and verbs' own tags from the advertised copy; a consumer's own tags stay |
| A10 | description newlines (N3) | `server()` collapses whitespace in descriptions |
| A11 | wire pieces private (N5, a2kay builds 3 more servers) | exported: `ErrorWire`, `ArgumentErrorMiddleware`, `ArgumentFault`, `lean`, `post_feedback_logs`, `ErrorMiddleware`, `UnknownToolMiddleware` |
| A12 | verb kind unknown to an app's middleware (a2kay) | `verbs.is_read(fn_or_tool)` |
| A13 | closed set of three surfaces (N10) | `Surface = str`; `surface_tags` no longer validates the name; `App(surfaces=("spoke",))` names extra ones; `tools()` refuses a tag outside built-ins + declared |
| A14 | API untyped failure answers `501` with the raw text (N1, bug) | API server guards every tool with `app.wire`: untyped → `500`, trace id, log line; the elicitation mapping stays only for `McpError` and for a verb that takes a `Context` |
| A15 | API: one etag for all reads (7) | `read(cache=False)`: no `ETag`, `Cache-Control: no-store` for that verb; the revision callable stays one per app |
| A16 | API: reads only, strip params, middleware, two mounts, fallback, spec bytes (8, N12) | `App.api(read_only=, shape=, middleware=, prefix=, fallback=, security=, same_origin=)`, `App.api_server()` (the private server, for tests), `App.openapi()` (bytes) |
| A17 | per-surface names (9) | no change: register under the long name with `group`, rename in `shape`; covered by a test so it stays working |
| A18 | `verbs.lint` has no suppression (10) | `# verbs: raw` on the line, with a reason after it; unlabeled hits still fail |
| A19 | README stale (11) | rewritten: `App`, surfaces, hooks, the policy table above |
| A20 | `App.feedback` has no group/cli name/surfaces/service name (a2web) | `App.feedback(..., group=None, surfaces=, service_name="mcp-feedback")`; `verbs.post_feedback_logs` public |
| A21 | `title` not in `annotations.title` (a2web) | `_verb` copies `title` into `ToolAnnotations` |
| C1 | `include` needs a bound instance; `--help` opens the vault (a2kay 6) | `App.include(Owner)` accepts a class: signature-only tools whose body raises `UnboundVerbError`; `CliHooks.call(name, kwargs)` supplies execution |
| C2 | CLI options shared across verbs, root description/epilog, group descriptions (N9) | `App.cli(shared=, description=, epilog=)`; group description = the first docstring line of the included owner, or `include(description=)` |
| C3 | `Cli.run` lets `FlagJsonError` / `ValidationError` escape (N7) | caught: stderr message, exit 2 |
| C4 | exit code by kind, defect code (N6) | `CliHooks.exit_codes: {kind: code}`, `defect_exit`; default keeps `cli_exit_code or 1` |
| C5 | render, notices, `exit_for`, through-server call (N13) | `CliHooks(call=, render=, after=, render_error=)`; every field optional |
| C6 | non-verb commands and exit code with a value (a2web) | `App.cli(commands={name: fn})`; a verb or command may return `verbs.Reply(value, exit_code=)` |
| C7 | CLI aliases (a2kay) | `App.cli(aliases={spelling: (group, verb)})` |
| C8 | `%` in docstring/Field help breaks `--help` (a2web 3, bug) | verb-cli escapes `%` in every `help=` |
| C9 | `list[scalar]` is a JSON flag (a2web) | verb-cli: `list[str|int|float|Path]` is a repeatable flag; JSON still accepted |
| C10 | lenient flag decoding / `forgive` (N8) | moves into verb-cli as `lenient=True` option of `kwargs_of`/`Invocation`: bare string for a JSON flag of union-with-str type, `name=value`, `flag=false`, `--x a,b` |
| O1 | sync verb answered `internal_error` on MCP (ogy G1, bug) | sync verbs run in a thread on every surface |
| O2 | a verb cannot see its surface; per-surface parameters (ogy G2) | `verbs.surface()`; `Annotated[T, verbs.Only("cli")]` |
| O3 | exit code beside a printed result (ogy G3) | `verbs.Reply(value, exit_code=)`: the CLI prints the value and exits with the code (else `CliHooks.exit_for`, else 0); MCP and API send the value alone, so a CLI that runs a verb through a server takes its code from `exit_for` |
| O4 | variadic positionals (ogy G4) | verb-cli `Annotated[list[T], POSITIONAL]` |
| O5 | flags before the command, shared across verbs (ogy G5) | `App.cli(shared=Cls)` |
| O6 | pinned MCP build: drop and refuse params, strict validation (ogy G6) | `drop_params` + `server(strict_input_validation=True)`, pinned by a test |
| O7 | declaring a verb imported FastMCP, +536 ms per CLI run (ogy G12) | `read`/`write` defer the import to `App.add` |
| P1 | a2kay plan.md deletion counts and a2web counts were wrong (a2web) | `plan.md` corrected with the real numbers and the a2effect migration prerequisite |

## Deferred (owner may overrule), each with its trigger

| item | why not now | trigger |
|---|---|---|
| `FlagSpec.to_json/from_json` fast-path table (a2kay) | the problem is `App()` importing FastMCP at start; measure before designing | a2kay adoption shows a CLI start over its budget |
| API knobs: `cache_control`, `max_query`, `etag_key`, `problem_type_base`, `reply`, `on_call`, `operation_overrides`, `spec_extra`, `extra_routes`, `spec_path` (api-stack probe) | no app asked for one; constitution: protection is earned | an adopting app names it with a failing test |
| FastAPI (api-stack probe) | refused: empty reply schemas, 422 noise, 405 not problem+json, no overloads/ETag | none; reopen only with a spike that beats the measured failures |
| `read(idempotent=)` (a2web) | MCP says `idempotentHint` means nothing on a read-only tool; accept the golden delta | an agent client misbehaves on it |
| sync `server()`/`cli()` for a2web helpers | document `asyncio.run(app.server())` | a2web adoption shows >3 helper modules fighting it |
| a2effect migration for a2web | an app-side prerequisite, not a `verbs` feature | filed in the a2web adoption bead |

## ogy addendum (probe-ogy.md)

Owner, 2026-12-02: ogy's own decisions are not inputs (vibe-coded); ogy is rewritten to the verbs shape. Rows O1 to O7 stay because each is generic (a2kay and a2web need the same), not because ogy has it.

| ogy point | status |
|---|---|
| `{exit_code, output}` MCP result shape, pinned `outputSchema` | dropped: ogy moves to the standard result (the value, `Reply` for an exit code) |
| `str` result over the API wrapped `{"text": [...]}`, `Field(alias="from")`, `RefusalError.reasons`, `a2effect` | dropped: ogy-side rewrite |
| `init/mcp/serve/hook` outside the registry | `App.cli(commands=)` already covers it |
| board HTTP (`/api/*`, SSE, SPA) | not a verbs concern; mount `await app.server()` where it needs it |

## Review of 0.3.0 (2026-12-03): what was fixed and what was left

Fixed, each with a test (`packages/verbs/tests/test_review_fixes.py`, `packages/verb-cli/tests/test_lenient.py`): alias leaf collision, `str` reply over the API, typed `bug` error on the API, bare-word fallback only for unions with `str`, bracket items of a repeatable flag, flag followed by a flag, positionals not spelled as flags, comma words on a repeatable flag, `hooks.call` with variadic arguments, `Reply(exit_code=0)`, typed-error check in the CLI, elicitation detection (`Context | None`, unresolved hints), `server(middleware=)` order, closest tool names, weak and listed `If-None-Match`, group description override, hoisting before `--`, usage errors returned not raised.
Closed at the owner's word (2026-12-03): the registry holds only declared verbs. `server()`, `cli()`, `api()` raise `ForeignToolError` for any other tool, so `App.cli` has one builder and never imports FastMCP for the tree; `verbs.lint` flags every `.registry` access unless the line says why (`# verbs: raw <reason>`). `ErrorWire.guard(drop_params=)` is removed: `verbs.drop_params` is the one way.
