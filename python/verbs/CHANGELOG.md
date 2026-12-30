# verbs — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(the ledger carries that). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

## Unreleased

- Scope schema-cache assertions to the owner function, including unrelated concurrent schema creation.

- Unreleased: typing declarations ⇒ Python 3.12 annotations; generic subscriptions, call arguments and results unchanged.
- changed: `verbs.lint` accepts a bare `# verbs: raw` (was: a reason was required)
- added: `cli/build_cli/Cli(command_docs=)`: help of `commands=` as data (was: their docstrings only); names must equal the commands
- fixed: the OpenAPI description of an operation is the tool's `description=` when the function has no docstring (was: empty)
- requires: `verb-cli>=0.11`

## 0.7.0

- changed: the CLI refuses an abbreviated flag (`--prev` for `--preview`) and a single-value flag given twice (shared ones too), both exit 2 (was: the abbreviation ran, the last value won, the first for a shared one); MCP and API unchanged
- requires: `verb-cli>=0.10`

## 0.6.0

- new: `verbs.Outcome(exit_code, output)`: the CLI prints `output` (nothing when empty) and exits with `exit_code`; MCP and the API send both fields; MCP advertises its output schema (every other verb still has none); `Reply(Outcome, exit_code=)` keeps the `Reply` code on the CLI
- new: `App.server(shared=)`, `App.build_server(shared=)`: a dataclass is optional arguments of every tool (`verbs.shared()` answers inside the verb); an instance is fixed by the server and not taken (`strict_input_validation` refuses it); a name that clashes with a verb parameter raises `DeclarationError`
- new: `App.build_cli(...)`: `App.cli(...)` without the await (no registry check)
- requires: `verb-cli>=0.9` (`MANY`, a flag that takes several words); a sync verb, a variadic positional and shared flags before or after the command need no change

## 0.5.0

- new: `verbs.contract` (a submodule, not re-exported): `async with session(api) as http` (`api` from `App.api`/`mount`, served in memory) with `await http.reply(verb, args)`, `await http.replies({verb: args})`, `await http.refusal(verb, args, status=)`, `http.openapi()` (copy, `info.version` `"0"`); `GET` for an operation the document gives `get`, else `POST` JSON; a refused call or another status raises `ContractError`; `steady(value, roots=, marks=)` (roots ⇒ `/example`, timestamps ⇒ `2026-01-15T09:30:00Z`, days ⇒ `2026-01-15`, then `(pattern, replacement)` marks); `dumps(value)`; `write_samples(directory, samples)`. Replaces a consumer's hand-written contract generator: its in-process call loop, sample normalizer and file writer ⇒ these

## 0.4.0

- new: `verbs.shared()` (the parsed shared options inside a CLI hook); `App.cli(shortcuts={spelling: (group, leaf)})`; `Cli.resolve(argv)` (the registry name and kwargs a command line asks for, nothing run)
- new: `DuplicateToolError`: two verbs that end with one name on a surface (after `shape`) refuse at build, MCP and API
- changed: `server()` applies `shape` first and the guard around what it returns (a refusal raised by a function `shape` wrapped is a typed error on the wire, was FastMCP's text)
- changed: `drop_params` keeps the tool's own schema (a lean tool stays lean, a full one stays full), minus the names
- changed: the API answers an unknown argument as `unknown_argument` with `details.takes` (was `invalid_argument`)
- changed: `Cli.run` returns a typed `AppError` raised while parsing (from `Lenient.refuse`) through `render_error` and the exit codes of its kind
- requires: `verb-cli>=0.6` (`Lenient(refuse=)`)

## 0.3.0

- new: `App(wire=ErrorWire(...), surfaces=(...))`; `app.wire` public; `ErrorWire(trace_id=, logger=, defect_message=, text=)`; `ErrorWire.result(exc)`
- new: `await App.server(**fastmcp_kwargs)` (`lifespan`, `auth`, `middleware`, `strict_input_validation` reach `FastMCP`); advertised list has no `group:`/`surface:` tags (a consumer's own stay) and one-line descriptions; `title` is copied to `annotations.title`
- new: exported `ErrorMiddleware`, `UnknownToolMiddleware` (`details.tools`, closest names), `ArgumentErrorMiddleware`, `ArgumentFault`, `lean`, `post_feedback_logs`, `is_read`, `drop_params`; unknown/invalid argument says `it takes ...`, `details={tool, argument, takes}`; `hint_for` consulted for both
- new: `shape` may return `None` (drops the verb); `drop_params(tool, *names)` removes parameters from schema and signature
- new: `Surface = str`, open set; `UnknownSurfaceError` at build; `App.tools(surface=)`
- new: `read(cache=False)`: no `ETag`, `Cache-Control: no-store` for that verb
- new: `await App.api(auth, etag, errors, read_only, shape, middleware, prefix, fallback, same_origin)`, `await App.api_server(...)`, `await App.openapi(prefix=)`
- changed: the API guards every tool with `app.wire`: untyped failure `501` with raw text => `500` with trace id and log line (bug fix); `501 elicitation_unavailable` only for `McpError` or a verb taking `Context`
- new: `App.include(owner_or_class, *, group, description=None)`: a class gives signature-only tools whose body raises `UnboundVerbError`; `CliHooks.call` runs them
- new: `await App.cli(shared=, description=, epilog=, aliases=, commands=, hooks=, lenient=)`; `CliHooks(call, render, exit_for, render_error, exit_codes, defect_exit)`; `Cli.run` catches `FlagJsonError` and `ValidationError` (stderr, exit 2)
- new: `verbs.Reply(value, exit_code=)`; `verbs.surface()` and `Annotated[T, verbs.Only(...)]`; sync verbs run in a thread (was: `internal_error` on MCP)
- new: `App.feedback(..., group=None, surfaces=, service_name="mcp-feedback")`
- new: `# verbs: raw <reason>` waives `verbs.lint` on that line; `verbs.lint` also flags any `.registry` access
- changed: `server()`, `cli()`, `api()` and `tools()` raise `ForeignToolError` for a registry tool not declared through `add`/`include` (was: a raw tool with full hints appeared on every surface); `App.cli` has one builder
- removed: `ErrorWire.guard(drop_params=)` (use `verbs.drop_params`)
- new: declaring a verb imports no FastMCP (`read`/`write` defer it to `App.add`); `DeclarationError` is the root of `UndeclaredToolError`, `UngroupedToolError`, `UnknownSurfaceError`, `UnboundVerbError`
- requires: `verb-cli>=0.5.0`

## 0.2.0

- new: `App.feedback(*, endpoint, api_key, extra_instructions=None)` adds the fixed `report_feedback(subject, note, request=None, response=None, wanted=None)` verb (OTLP/HTTP logs, best-effort: a failure is logged, never raised; `{"sent": bool}` says a send was attempted); folded in from `mcp-feedback` 0.3.1
- changed: `report_feedback` is now declared `openWorldHint=True` (it posts to an external endpoint; mcp-feedback said False)
- changed: `App.add(fn, *, group)` and `App.include(owner, *, group)` take `group` with no default (`group=None` says flat, on purpose); `UngroupedToolError` when a flat tool is named `<group>_...` of an existing group (raised by `tools()`, `server()`, `cli()`, `api()`)
- new: the CLI names a grouped verb without its `<group>_` prefix (MCP and API names unchanged); every OpenAPI operation of a grouped tool carries `tags: [group]`
- removed: the `testing` extra (httpx is a runtime dependency now)
- removed from the shelf, not deprecated: `mcp-feedback`, `mcp-arg-errors` (its code lives in `verbs`), `mcp-result-wire`, `argparse-mcp`; their tags stay

## 0.1.0

- new: package born as `mcp-http` 0.1.2 (git mv, behaviour unchanged): `await mount(server, *, etag=None, errors=None, title="API", version="0") -> Starlette`, `await document(...)`, `MAX_QUERY`, `PROBLEM`, `ElicitationUnavailableError`; testing helpers `testing_query`, `testing_stale304`, `testing_degradation`
- new: `App(name, *, version, instructions=None)` with `.registry` (the one FastMCP), `.add(fn, *, group=None)`, `.include(owner, *, group=None)`, `await .tools(surface=None)`, `await .server()`; `read(*, open_world, name, title, description, surfaces)`, `write(*, destructive, idempotent, open_world, ...)`; `require_declared(server)`; `UndeclaredToolError`; `Surface`
- `mount` and `document` now raise `UndeclaredToolError` for a tool missing any of the four hints (was: accepted); `import verbs` imports neither fastmcp nor starlette
- new: `await App.cli()` -> `Cli` (`<group> <verb> --flags` from each signature through verb-cli; `.parse(argv)`, `.parser(prog=)`, `.names()`, `await .run(argv)` prints the value as JSON and exits with the error's `cli_exit_code`, an untyped failure a defect with a trace id and exit 1); `await App.api(*, auth, etag=None, errors=None)` (auth required, no default; MCP middleware never reaches it, replies are plain JSON)
- new: `App.server()` guards every tool (typed error as its own envelope, anything else a defect with a trace id) and adds the argument-error middleware: `invalid_argument` names the argument, `unknown_argument` says the client's tool list is stale; `App(hint_for=(tool, argument) -> str | None, shape=tool -> tool)` are the app's two hooks; the MCP tool list is trimmed (no null or false default, no nested `additionalProperties: false`, no output schema)
- new: `python -m verbs.lint <dir>` fails on a raw `.tool(`, `add_tool(` or `from_function(`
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
