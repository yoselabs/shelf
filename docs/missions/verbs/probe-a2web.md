# Probe: what a2web needs that `verbs` 0.2.0 does not give

Read-only probe, 2026-12-02. a2web = `/Users/iorlas/Workspaces/a2web` (main checkout, HEAD `11bdaff`, a2web v0.49.x).
Read: verbs `_app.py _cli.py _feedback.py _wire.py _arg_errors.py _problem.py _schema.py _declare.py _registry.py lint.py`,
verb-cli `__init__.py verbs.py testing.py`, CHANGELOG, plan.md. Not read: verbs README is stale (still the mcp-http text).
Two experiments ran in the shelf venv (a2web's code untouched): (1) a verbs `App` with an a2web-shaped tool, listed and called over
`fastmcp.Client`; (2) `verb_cli.GroupedCli` with a docstring and a Field description containing `%`. a2web's tests were NOT run.

Paths below: `A:` = `/Users/iorlas/Workspaces/a2web/src/a2web/`, `T:` = `/Users/iorlas/Workspaces/a2web/tests/`.

## 0. Findings that change the plan

| # | finding | evidence |
|---|---|---|
| 1 | a2web does NOT hand-roll arg-error handling. plan.md:27 says it does. A missing argument reaches the agent as raw pydantic text. Adoption is a behaviour gain, and a golden delta. | `T:contracts/wire/errors/missing_required_arg.json` is `2 validation errors for call[query]\nurl\n  Missing required keyword only argument [type=...` |
| 2 | `verbs` needs `a2effect>=0.3`; a2web pins `a2effect-v0.1.0` (`pyproject.toml:269`). 0.2.0 changed the envelope from `{type, kind, base_kind, cause, envelope_version:"1"}` to `{code, message, hint, retryable, details, envelope_version:"2"}`, made `InputError`/`InfrastructureError`/`AuthError`/`PolicyError` abstract, and requires a `code` on every concrete subclass. a2web subclasses them with no `code`: `A:state.py:187` `ResourceUnavailable(InfrastructureError)`, `A:packages/llm_extract/errors.py:8` `LLMNotAvailable(AuthError)`, `A:request_identity.py:52` `DuplicateRequestId(InputError)`. The adoption PR is also an a2effect migration, and the error wire changes for every installed agent. | a2effect CHANGELOG 0.2.0 and 0.4.0; probe output `{'code': 'internal_error', ..., 'envelope_version': '2'}` against a2web golden `tool_body_exception.json` (`envelope_version: "1"`, `kind: "bug"`, `cause{...}`) |
| 3 | verb-cli bug (generic, ours): `%` in a docstring first line or a Field description breaks `--help`. argparse `%`-expands `help=`. a2web's `fetch_raw` docstring first line is `**Fallback only — prefer `query` for ~95% of web reads.**` (`A:routers.py:280`). Reproduced: `web -h` prints a garbled group list; a Field description with `95% of x` crashes `web query -h` with `TypeError: %o format`. a2web's own `~95%%` typo golden (`T:contracts/cli/README.md`) shows the same trap in the Typer days. | `verb_cli/verbs.py` `sub_parser(... help=_first_line(doc))` and `to_argparse(... help=spec.help)` never escape `%` |
| 4 | `App.server()` takes no FastMCP kwargs, so a2web cannot pass `lifespan=` or `auth=`. Both are used today. | `A:server.py:88-92` (lifespan), `A:server.py:301` (`auth=provider`) |
| 5 | A typed error raised by a MIDDLEWARE is not rendered. `verbs` renders typed errors in `ErrorWire.guard` (tool body only) and `ArgumentErrorMiddleware` (pydantic `ValidationError` only). a2web's `RequestIdGuardMiddleware` raises a typed `DuplicateRequestId` from `on_call_tool`; today `TypedErrorEnvelopeMiddleware` sits outside it and renders it (`A:server.py:24-28`). With verbs nothing does, so FastMCP masks it to a generic ToolError. `verbs._wire.ErrorWire` is private and `App` keeps no handle on it. | `A:request_identity.py:101-111`; `verbs/_app.py:77-80` builds a local `wire` |
| 6 | The defect policy differs. a2web puts the REAL exception text in the reply (`quarantine(exc)`: "Internal error (UnexpectedDefect): orchestrator failed during the tier loop", plus `cause.message`), and a test pins that ("the whole point is that the REAL cause survives"). verbs says `internal error; trace_id=...` and never the original text. | `A:error_wire.py:105-110`; `T:contracts/test_wire_contract.py:385-405`; probe output |

## 1. Inventory: every a2web need, with the verbs answer

Judgment key: G = generic (another app would write nearly the same). S = a2web-specific.

### 1.1 Tool registration and hints

| # | a2web (file:line) | what it does | verbs | judgment and hook |
|---|---|---|---|---|
| 1 | `A:routers.py:50-55, 61-67, 233-237, 324-334` | `@mcp.tool(name=, annotations=ToolAnnotations(title=, **_READ_ANNOTATIONS), tags={"read"})` x3, closures over `components` | covered by `verbs.read/write` (`_declare.py:61-86`), `App.include(owner, group=)` for a class holding `components` (closures also work through `App.add`) | G. Rewrite: tools become methods of a small class that holds `Components`. No gap. |
| 2 | `A:routers.py:50-55` | reads declared `idempotentHint: False` (a page changes between fetches); `T:contracts/wire/list_tools.json` pins it | `read()` hard-codes `idempotent=True` (`_declare.py:61-75`); probe confirms `idempotentHint=True` | G, minor. MCP spec says `idempotentHint` means nothing when `readOnlyHint` is true, so accept the delta. If an app wants the nuance: `read(..., idempotent: bool = True)`. Recommend: accept the delta, add nothing. |
| 3 | `A:routers.py:63` etc. | `ToolAnnotations(title=...)`: the golden has the title BOTH in `annotations.title` and top-level `title` | `_verb` puts `title` only on the tool, not in annotations (probe: `annotations title=None`, top-level title present) | G. Clients that read `annotations.title` lose the name. Proposed: `_verb` copies `title` into `ToolAnnotations(title=)`. One line. |
| 4 | `A:routers.py:64,236,333` | tags `{"read"}`/`{"write"}` | replaced by `surface:*` tags; nothing in a2web reads the old tags (grep: only these 3 lines) | covered; delete. |
| 5 | `A:server.py:100-107` | `cookies_refresh` registered only when `expose_cookies_tool`; today the CLI ALSO loses `a2web cookies refresh` when the flag is off, because the CLI is derived from the MCP server (README:412 tells the user to set the flag "for CLI use") | `surfaces=` per verb (`_declare.py:24-30`) | covered, and better: `surfaces=("cli","mcp") if flag else ("cli",)` keeps the CLI command always. Behaviour change to announce. |
| 6 | `A:routers.py:384-410`, `T:capabilities/agent_invoked_feedback/test_report_feedback_tool.py:40-60` | `report_feedback` always registered; endpoint and key blanked to `""` when `feedback_enabled` is false, so the tool returns `sent=False` | `App.feedback(endpoint=, api_key=)` (`_app.py:131`, `_feedback.py`): empty strings give `sent=False` | covered. Gap in detail: `feedback()` registers with `group=None` and all three surfaces, no `surfaces=`, no CLI name (see 1.4 #19). |
| 7 | `A:routers.py:35`, `pyproject.toml:136-142` | `mcp-feedback` import | `verbs._feedback` is the same code (changelog 0.2.0) | covered. Diffs: `openWorldHint` False -> True (golden delta), `outputSchema` dropped. |
| 8 | `A:feedback_transport.py` (55 lines), `A:fetcher/pipeline.py:200,266` | a2web's MECHANICAL reporter (a fetch hit a warning hint) POSTs the same OTLP/HTTP logs payload with its own copy of the poster, `service.name="a2web-feedback"`, scope `a2web.feedback`, gated on a2web settings | `verbs._feedback.post_feedback_logs` has the same shape but is private (`_feedback`), not exported in `verbs.__all__` | G (the file's own docstring says "owns its own copy of this same POST shape"). Proposed: export `verbs.post_feedback_logs` as public, a2web deletes `feedback_transport.py`'s poster and keeps only its payload building. Also `register()` hardcodes `service.name="mcp-feedback"` (`_feedback.py:121`): backends that route on service name see "mcp-feedback" for all apps. Proposed: `App.feedback(service_name=)` defaulting to `App.name`. Behaviour note: a2web today sends "mcp-feedback" for the agent tool, so keeping the default preserves it. |
| 9 | `T:architecture/test_tools_return_pydantic_not_str.py:18-52` | AST test matches `@mcp.tool` decorators | `verbs.lint` bans exactly those decorators (`lint.py`) | the test must be re-aimed to `@verbs.read/@verbs.write` or deleted and `verbs.lint` added to the gate. a2web-side work, no verbs gap. |

### 1.2 MCP server construction, startup, auth

| # | a2web | what it does | verbs | judgment and hook |
|---|---|---|---|---|
| 10 | `A:server.py:75-110` `build_mcp_server(settings=, components=, **fastmcp_kwargs)` | builds `FastMCP(name, instructions, lifespan, **kwargs)` | `App.server()` builds its OWN `FastMCP(name, version, instructions)` (`_app.py:68`); no kwargs | G. The gap for #11 and #12. Proposed: `await app.server(**fastmcp_kwargs)` forwarded to the `FastMCP(...)` constructor (`lifespan=`, `auth=`, `middleware=`, `on_duplicate=`). |
| 11 | `A:server.py:88-92` lifespan: `finally: await parts.aclose()` | unwinds the `ResourceScope` (sqlite, browser, LLM) when the server stops | none. The built server cannot take a lifespan after construction (FastMCP's `lifespan` is a constructor argument as far as read at `fastmcp/server/server.py:333`; no setter looked for). | G (every app with resources). Hook: `server(lifespan=...)` (via #10) or `App(lifespan=)`. |
| 12 | `A:server.py:150-310` `build_google_provider`, `serve_http_main` | FastMCP-native Google OAuth provider with a FileTree token store, passed as `FastMCP(auth=provider)`; fail-closed env checks | `App.api(auth=)` is the HTTP API gate only. No MCP-surface auth. | The auth code is S (stays). The hook is G: `server(auth=provider)` via #10. |
| 13 | `A:server.py:65-72`, `A:server.py:113-136` | `GET /health` custom route (Dockerfile HEALTHCHECK), `mcp.custom_route(...)` | returned server is a plain FastMCP, so `custom_route` works | covered. |
| 14 | `A:server.py:107-109` | three `mcp.add_middleware` calls, ORDER load-bearing | `App.server()` adds `ArgumentErrorMiddleware` last-built but FIRST-added (outermost), and returns the server for more middleware (docstring `_app.py:63`) | covered, with the #5 caveat: the a2web middlewares sit inside the argument one. a2web's order comment (`A:server.py:24-31`) must be rewritten. |
| 15 | `A:server.py:76-84, 99`, `A:components.py` | `build_mcp_server` is SYNC and is called from ~15 test helpers and `main()` (`T:_helpers/mcp.py:62`, `T:contracts/wire_harness.py:129`, `T:capabilities/app_composition/*`) | `App.server()`, `.cli()`, `.tools()` are all `async` (FastMCP 3 `list_tools` is async) | G, friction not gap. a2web wraps `asyncio.run(app.server())` at the 2 entrypoints and makes the helper async. The sync tests (`test_server_declares_connection_time_instructions`, `test_main_entrypoint_exists_and_callable`) change. Untested: building the server in one `asyncio.run` and running it with `FastMCP.run()` in another. |
| 16 | `A:server.py:51-52`, `T:capabilities/app_composition:66` | `instructions=` | `App(instructions=)` | covered. |
| 17 | `A:server.py:55-72` `_configure_logging` | a2web's logger tree with `propagate=False` + NullHandler "so a record escaping to the root logger's default stderr writer can interleave with the JSON-RPC stream" | `ErrorWire` logs `internal_error trace_id=... exc_info` on stdlib logger `verbs._wire` (`_wire.py:88-92`, `logger=` exists but `App` never passes it). The probe printed the traceback to stderr. | G. Hook: `App(logger=)` or `App(on_defect=(exc, trace_id) -> None)` so a2web routes defects into its own events (`A:log.py`, `A:events/`). Today a2web logs NO defect at all in `guard_tool`, so this is a gain, but it lands on the root logger unless hooked. |

### 1.3 Error handling

| # | a2web | what it does | verbs | judgment and hook |
|---|---|---|---|---|
| 18 | `A:error_wire.py:78-95` `guard_tool` | wraps each tool; `AppError` -> `ToolError(prose) from exc`; other -> `quarantine`; lets `FastMCPError` through | `ErrorWire.guard` (`_wire.py:125-147`) | covered, with differences below. |
| 19 | `A:error_wire.py:98-120` `TypedErrorEnvelopeMiddleware` | recovers the typed error from `__cause__` and returns `ToolResult(is_error=True, content=prose, structured_content={"error": envelope})` | `ErrorWire.result` does the same at the tool boundary, no middleware | covered for tool-body errors. Not covered for middleware errors: see 0.#5. Hook: `App.error_result(exc: Exception) -> ToolResult` (public, same `ErrorWire` the guard uses), or a public `verbs.ErrorMiddleware`. G. |
| 20 | `A:error_wire.py:60-75` prose `"{Label} ({Type}): {msg}\n\nHint: {hint}"`, label table, pinned by `T:contracts/wire/errors/tool_body_exception.json` | agent-readable text of an error | `envelope_text` (`_wire.py:48-65`): `msg\nHint: ...\nDetails: {json}`. `ErrorWire(text=)` can change it but `App.server()` constructs `ErrorWire(UnexpectedDefect)` with no knobs (`_app.py:76`). `kind_label` is a2effect's. | Text format is a wire delta for installed agents. a2web-specific preference only if the owner insists on the old prose; G otherwise. Hook: `App(error_text=(error, envelope) -> str)`. Same for `passthrough=` (a2web lets `FastMCPError` through; nothing in a2web raises one deliberately: grep for `FastMCPError|ToolError` found only `error_wire.py`, so `passthrough` is not needed). |
| 21 | `A:error_wire.py:98-110` | real cause in the reply | refused by design (0.#6) | S policy question for the owner, not a hook: `a2effect.quarantine` text vs a trace id. If a2web must keep it: `App(defect=(exc, trace_id) -> AppError)` (the `ErrorWire` first argument already is that). |
| 22 | none (a2web has no arg-error code) | validation failures | `ArgumentErrorMiddleware` + `render_fault` (`_arg_errors.py`, `_problem.py`): `invalid_argument` names the argument, unknown argument says "your client's tool list is stale" | covered. Probe: `url: Missing required keyword only argument`. Only the FIRST fault is reported (a2web golden lists both). Hook `hint_for` unused by a2web. |
| 23 | `A:request_identity.py` (132 lines) | refuses a duplicate in-flight MCP request id (transport bug, a2web-tvn) | none | The middleware is S-ish today, but the cause is a transport bug any HTTP-served FastMCP app has (a2kay too). Keep it in a2web; upstream fix is the plan. Needs #19 to render. |
| 24 | `A:wire.py` (255 lines) `EnvelopeContentMiddleware`, `_TSV_FIELDS`, `encode_envelope` | re-derives `content[0].text` as per-field TSV from `structured_content` | none; plan.md:130 says "promote LeanReplyMiddleware only after a2web shows it needs the same". It does: this is the same mechanism (a2kay lean reply). | The mechanism (`ToolResult` -> text from structured content, per-tool field table, never touch `is_error`) is G; the table `_TSV_FIELDS` and the guards are S. Works today as a plain middleware on the returned server. Proposed (phase 2): `verbs` ships `ReplyMiddleware(fields_for: tool -> tuple[str, ...])` on `lean-wire`; not needed for adoption. Check: with `output_schema=None` FastMCP still emits `structured_content` for a pydantic return (`fastmcp/tools/base.py:357-360`: dict after `to_jsonable_python`), so the middleware's `isinstance(structured, dict)` guard still holds. |
| 25 | `T:contracts/test_wire_contract.py:535-600` `test_a2web_matches_the_resolved_mcp_substrate` | AST walk over `src/a2web` for `ToolResult(...)` keyword drift; floor `checked >= 2` counts `ToolResult(` in `error_wire.py` and `wire.py` | gone with `error_wire.py` | the floor falls to 1 and the test fails by its own anti-vacuity assert. a2web-side edit (floor 1 or re-aim at `verbs`). |

### 1.4 CLI

a2web CLI today: Typer, `A:cli.py` (343 lines): `web query`, `web fetch_raw`, `cookies refresh`, `feedback report`, `serve`, `health`, `version`.

| # | a2web | what it does | verbs / verb-cli | judgment and hook |
|---|---|---|---|---|
| 26 | `cli.py:145-190` `_make_command`, `field_to_typer_annotation` | signature -> options, `Field(description)` -> help, kw-only -> options | `verb_cli.flags_of`, `to_argparse` | covered (same derivation, better tested). |
| 27 | `cli.py:63-80` `_TOOL_GROUPS` literal table: `fetch_raw -> web fetch_raw`, `cookies_refresh -> cookies refresh`, `report_feedback -> feedback report` | CLI placement independent of MCP name | `group=` plus `<group>_` prefix strip (`verbs.py` GroupedCli). `query`/`fetch_raw` in `group="web"` work (names keep underscore, probe-checked). `cookies_refresh` in `group="cookies"` -> `cookies refresh` works. `report_feedback` cannot be `feedback report`: `App.feedback` has no group and the leaf would stay `report_feedback`. | The first two are covered. The third: CLI command for the fixed verb changes to `a2web report_feedback` (a documented-command break). G hook: `verbs.read/write(..., cli=("feedback","report"))` for a CLI name that differs from the MCP name, and `App.feedback(group=, cli=)`. a2web-specific: the names themselves. |
| 28 | `cli.py:154-160` `_assert_table_covers_tools`, `cli.py:240-245` | a tool with no CLI placement is a build error | `GroupedCli`: ungrouped tool is flat; `UngroupedToolError` when a flat tool is named `<group>_...` | covered by a different rule; a2web loses the "every tool needs explicit placement" strictness, gains "no table to forget". |
| 29 | `cli.py:196-232` per-command teardown: `await components.aclose()` in `finally`, or the aiosqlite worker thread keeps the process alive | resource unwind after one command | `Cli.run(argv)` is an `async` coroutine and has no after-hook (`_cli.py:21-40`) | The caller owns the loop, so a2web can write `try: return await cli.run(argv) finally: await parts.aclose()`. Not a hard gap. G if a hook is wanted: `App(lifespan=)` entered by `Cli.run` too (same hook as #11), so MCP and CLI share one teardown. |
| 30 | `cli.py:128-148` `_emit` | compact JSON of `dump_model_for_wire(result)`, `separators=(",",":")`, `default=str`, `ensure_ascii=False` | `Cli.run`: `TypeAdapter(Any).dump_json(value)` (`_cli.py:12,39`): compact, UTF-8, pydantic serializers incl. `PruneEmpty` | covered in kind; byte parity NOT checked (a non-pydantic non-JSON value raises where `default=str` did not). a2web's goldens that pinned bytes are empty already (`_PAYLOAD_CASES = []`, `T:contracts/test_cli_contract.py:120`). |
| 31 | `cli.py:277-343` `serve --transport {stdio,http} --host --port` | runs the MCP server | none: `Cli` holds only verbs; no non-verb command | G (every MCP app has `serve`). Two shapes: (a) `serve` is a verb with `surfaces=("cli",)`, but `server.run()` calls `anyio.run` and cannot run inside the already-running `Cli.run` loop; it would need `run_async`, and a verb that never returns breaks the print-and-exit contract; (b) proposed: `Cli.add_command(name, fn, help)` for plain sync commands outside the registry, run before the event loop. Recommend (b). `Enum`/`Literal` choice flags already work (`choice_flags_of`). |
| 32 | `cli.py:300-336` `health` | prints `{"status","version"}`; exit 1 when degraded | a verb returning a dict exits 0; only a raised typed error sets an exit code, and then the payload goes to stderr as text | G. Proposed: a verb may return `verbs.Exit(code, value)`, or `Cli.run` honours a `cli_exit_code` on the returned value. Or model it as a typed `InfrastructureError` (exit 75 via `cli_exit_code`), which changes the printed payload and exit code (1 -> 75). |
| 33 | `cli.py:339-343` `version` | `{"version", "cookies_tool"}` | none | G for the version half. Proposed: `Cli` answers `--version` from `App.version` for free. `cookies_tool` is S; goes with `add_command`. |
| 34 | `cli.py:165-167`, `T:contracts/cli/err_*.json` | errors during a command | Typer: uncaught exception -> traceback, exit 1 (no typed rendering at all) | covered, a gain: `Cli.run` prints the error text on stderr and exits with `cli_exit_code` (input 2, auth/policy 77, infra 75, else 1). Exit codes CHANGE for failures that were 1. |
| 35 | `cli.py:101-125` | `Annotated[T, Field(description)]` incl. `list[str] | None` as a REPEATED option (`--link-roles nav --link-roles meta`) | verb-cli: any non-scalar is ONE JSON flag: `--link-roles '["nav"]'` (probe-checked) | G. CLI usage change for the one list parameter (`link_roles`, on `query`, `fetch_raw`). Proposed (optional): `list[scalar]` as a repeatable flag in verb-cli (`action="append"`). |
| 36 | `cli.py:253-262` Typer niceties: rich help panels, `no_args_is_help`, shell completion (`add_completion=False`), no prompts, no progress bars, no colour logic, no env-var flags (`envvar=` unused: grep) | | argparse: plain help, bare `a2web` errors with usage (exit 2) instead of printing help | nothing a2web used is lost except rich panels and `no_args_is_help` (exit-0 help). `required=True` subparsers could print help; trivial. |
| 37 | `T:contracts/test_cli_contract.py` (294 lines) + `T:contracts/cli/*.json` (17 files, ~170 lines) + `T:contracts/cli/_captured_with.py` (162) + `T:contracts/cli/README.md` | Typer `CliRunner` replay of goldens (help text, errors, payloads) | `verb_cli.testing.assert_help_tree` (help explains itself); `Cli.parse`/`.run` | Every Typer-rendered golden (`help_*`, `err_*`) is invalid; `CliRunner` import goes. Rewrite as `Cli.run` in-process with the same stubs (`_pinned` fixture stays). No hook missing. |
| 38 | `cli.py:17-45` | docstring: why NOT carried over (`--format`, `--json`, `schema`...) | n/a | nothing to carry. |

### 1.5 Config, settings, reply shaping, models

| # | a2web | verbs | judgment |
|---|---|---|---|
| 39 | `A:settings.py` (390 lines, `env_prefix="A2WEB_"`), `A:server.py:169-210` unprefixed-env guard | none, and none wanted | S. Stays whole. |
| 40 | `A:components.py`, `A:state.py` composition root, `Lazy[T]` thunks, cold-start laziness test | none | S. The `Components` object is the test seam (`build_mcp_server(components=)`). With verbs: a `build_app(components) -> App` factory. `T:architecture/test_cold_start_laziness.py` and `test_one_composition_root.py` should be unaffected; not run. |
| 41 | `A:models.py` (915), `A:fetcher_response.py` (1428), `A:hints.py` (891) `PruneEmpty` response models | none | S. Return annotations stay; verbs derives no output schema (`output_schema=None`), which drops `outputSchema` from `list_tools.json`. |
| 42 | `T:contracts/wire/list_tools.json` (265 lines), 9 `call/*.json`, 2 `errors/*.json` | `lean(schema)` (`_schema.py`) trims `default: false`, null alternatives, nested `additionalProperties: false`; `outputSchema` removed | The goldens carry full pydantic schemas (e.g. `"default": false`, `anyOf [..., null]`) and an `outputSchema`; all three tool entries change. Goldens move through `A2WEB_ACCEPT_WIRE_DELTA=<slug>` (`DELTAS.md`), so each delta needs a reason slug. This is the agent-visible surface of an installed tool: a size win but not a "zero delta" migration. |
| 43 | `A:routers.py:171-` tool descriptions with `**Primary web-fetch tool...**`, disclosure sentence, `~95%` | `description=` or docstring; verbs uses the docstring | covered. See 0.#3 for the `%` hazard on the CLI side. |
| 44 | `Dockerfile:100-108`, `pyproject.toml:269-292` | entrypoints `a2web = a2web.cli:main`, `a2web-serve = a2web.server:serve_http_main`; typer, mcp-feedback deps | n/a | a2web-side: drop `typer` (and the docling-vs-typer comment, `pyproject.toml:30-36`), `mcp-feedback`; add `verbs` and bump `a2effect`. |
| 45 | `A:server.py:113-136` + `Dockerfile` HEALTHCHECK | `/health` route | none needed | covered (custom_route). |

## 2. What a2web DELETES on adoption, and what it keeps

Measured from `wc -l` on a2web `main`.

| file | now | after | note |
|---|---|---|---|
| `A:cli.py` | 343 | ~70 | keep: `main()`, `serve`, `health`, `version` (~60 lines, until `Cli.add_command` exists these stay as the argparse wrapper around `Cli.run`). Typer derivation (~190 lines) goes. |
| `A:error_wire.py` | 120 | 0 | `guard_tool`, middleware, prose label table go. Only if 0.#5/#19 is solved; otherwise ~25 lines of a render-the-middleware-error shim stay. |
| `A:routers.py` | 406 | ~385 | `_READ_ANNOTATIONS`, 3 `ToolAnnotations(...)` blocks, 3 `@guard_tool`, the `mcp_feedback` import and `register_feedback_tools` (~27 lines) shrink to decorators + `app.feedback(...)`. Closures become a class holding `components`: re-indentation, not a line saving. |
| `A:server.py` | 310 | ~290 | `build_mcp_server` becomes `build_app` + async `server()`. Auth, health route, `serve_http_main`, env guards stay. |
| `A:feedback_transport.py` | 55 | ~25 | only if `verbs.post_feedback_logs` is exported (row 8). |
| `A:request_identity.py`, `A:wire.py` | 132 + 255 | same | stay. |
| `pyproject.toml` | | | -typer, -mcp-feedback, +verbs, a2effect >= 0.3 |
| `T:contracts/test_cli_contract.py` + `T:contracts/cli/*` | 294 + ~330 | rewrite | argparse goldens; not a deletion. |
| `T:contracts/wire/list_tools.json`, `errors/*.json` | 265 + ~50 | re-blessed | with delta slugs. |

Source reduction: about -390 lines gross (`cli.py` -270, `error_wire.py` -120), about -330 net of the new app-builder class, the retained operational commands and the middleware shim. plan.md:123's "about -450" assumed `serve`/`health`/`version` and the middleware error render also vanish; they do not.

**What these counts do not measure:**
- Behaviour, not lines: error text format, error envelope v1 -> v2 (new `code`, no `kind`/`cause`), defect text hidden, `idempotentHint` and `annotations.title` and `openWorldHint` of the feedback tool, `outputSchema` removed, lean schema, argument-error wording, one-fault-only argument errors, the `feedback report` command rename, the `--link-roles` flag form, exit codes (1 -> 2/75/77), `cookies refresh` available without the flag. Every installed MCP client sees the first seven.
- The a2effect 0.1.0 -> >=0.3 migration (3 concrete error classes need a `code`; other `a2effect` users in 8 files not audited line by line).
- Test rewrites: the CLI contract suite and 14+ wire goldens, ~15 test helpers that call a sync `build_mcp_server`, one AST test re-aimed, `test_a2web_matches_the_resolved_mcp_substrate` floor.
- Lines added in verbs for the hooks below (small, but count against the shelf).
- Nothing was executed against a2web: no gate run, no real `Cli.run` over its tools, no check of `FunctionTool.from_function` on bound methods with a2web's real signatures (probe used a similar one-method class).

## 3. Hooks verbs needs so a2web keeps its own code without forking

| hook | lets a2web keep |
|---|---|
| `server(**fastmcp_kwargs)` (or `App(lifespan=, auth=)`) | `ResourceScope` teardown, Google OAuth provider |
| `App.error_result(exc)` / public error middleware | `RequestIdGuardMiddleware` raising typed `DuplicateRequestId` |
| `App(error_text=, defect=, logger=/on_defect=)` | prose format, real-cause policy (owner decision), a2web event log for defects |
| `Cli.add_command(name, fn)` + `--version` | `serve`, `health`, `version`, `cookies_tool` |
| verb may set its exit code | `health` exit 1 on degraded with the JSON payload on stdout |
| `cli=(group, name)` on `read/write` and `App.feedback(group=, cli=, surfaces=, service_name=)` | `feedback report`, `report_feedback` off the API, a2web `service.name` |
| `read(..., idempotent=)` (optional), title copied into annotations | list_tools golden |
| public `verbs.post_feedback_logs` | the mechanical reporter, deleting its duplicate poster |
| verb-cli: escape `%` in help; optional repeatable `list[scalar]` flag | `--help` correctness; `--link-roles nav --link-roles meta` |
| (phase 2) `ReplyMiddleware(fields_for)` over `lean-wire` | `wire.py` TSV text channel (works today as plain middleware) |

## 4. Table: gap, evidence, generic?, proposed verbs shape

| gap | evidence | generic? | proposed verbs shape |
|---|---|---|---|
| FastMCP kwargs (`lifespan`, `auth`) cannot reach `App.server()` | `A:server.py:88-92,301`; `_app.py:68` | yes | `await app.server(**fastmcp_kwargs)`; also `App(lifespan=)` shared by `Cli.run` |
| Typed error raised by a middleware is unrendered | `A:request_identity.py:101-111`, `A:server.py:24-28`; `_app.py:77` keeps `wire` local | yes | `App.error_result(exc) -> ToolResult`, or public `ErrorMiddleware` |
| Error text, defect policy, defect logger not configurable | `A:error_wire.py:60-110`; `_app.py:76`; `_wire.py:88-100` | yes (text), policy is owner's call | `App(error_text=, defect=, logger=)` forwarded to `ErrorWire` |
| No non-verb CLI commands (`serve`, `health`, `version`) | `A:cli.py:277-343` | yes | `Cli.add_command(name, fn, help=)` run before the loop, plus built-in `--version` |
| Verb cannot set exit code with a value | `A:cli.py:318-336` (`health`) | yes | return `verbs.Exit(code, value)` or honour `cli_exit_code` on result |
| CLI name independent of MCP name; `App.feedback` has no group, CLI name, surfaces, service name | `A:cli.py:63-68`; `_app.py:131`; `_feedback.py:121` | yes | `cli=("feedback","report")` on `read/write`; `App.feedback(group=, cli=, surfaces=, service_name=)` |
| `read()` forces `idempotentHint=True` | `A:routers.py:50-55`; `_declare.py:61-75`; `list_tools.json` | marginal | accept delta; optionally `read(idempotent=True)` |
| `title` not copied into `annotations.title` | probe `annotations title=None`; golden has it | yes | `_verb`: `ToolAnnotations(title=title, ...)` |
| `%` in docstring/Field breaks `--help` | probe; `A:routers.py:280`; `verb_cli/verbs.py` | yes (bug) | escape `%` in every `help=` in verb-cli (`%%`) |
| `list[str]` is a JSON flag, not repeatable | `A:routers.py` `link_roles`; probe `--link-roles '["nav"]'` | yes | verb-cli: `list[scalar]` -> `action="append"` (optional) |
| `post_feedback_logs` private; a2web has a duplicate | `A:feedback_transport.py`; `_feedback.py:60` | yes | export `verbs.post_feedback_logs` |
| a2effect pin 0.1.0 vs `verbs` needs >=0.3 (envelope v2, `code` required) | `pyproject.toml:269`; `A:state.py:187`, `llm_extract/errors.py:8`, `request_identity.py:52`; a2effect CHANGELOG | n/a (migration cost) | none in verbs; list in the adoption bead as a prerequisite PR |
| Real-cause-in-reply vs trace-id-only | `T:contracts/test_wire_contract.py:385-405`; `_wire.py:81-100` | a2web-specific preference | owner decision; hook is `App(defect=)` |
| Async-only `server()/cli()` vs sync a2web entrypoints and ~15 test helpers | `A:server.py:75`; `T:_helpers/mcp.py:62` | yes (friction) | none; document `asyncio.run(app.server())`; optionally `server_sync()` |
| TSV text-channel reply shaping | `A:wire.py`; plan.md:130 | mechanism yes, table no | phase 2 `ReplyMiddleware(fields_for)`; works today as plain middleware |
| Wire goldens move (schema trim, outputSchema, hints, envelope, text) | `T:contracts/wire/*`, `DELTAS.md` | n/a | none; each delta needs an `A2WEB_ACCEPT_WIRE_DELTA` slug and an owner yes |
