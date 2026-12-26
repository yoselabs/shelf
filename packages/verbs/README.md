# verbs

**Declare each verb once; get the same MCP server, CLI and HTTP API in every app.** The one registry is FastMCP. A verb
carries four hints it cannot forget; each surface is a projection of the registry, never a second list.

```python
import verbs

app = verbs.App("a2web", version="1", instructions="...", wire=verbs.ErrorWire(UnexpectedDefect))

class Pages:
    @verbs.read(open_world=True, title="Query a page")
    async def query(self, url: str) -> Page: ...

    @verbs.write(destructive=False, idempotent=True, open_world=False)
    async def save(self, url: str) -> Saved: ...

app.include(Pages(), group="page")            # group has no default: group=None says flat, on purpose
server = await app.server(lifespan=...)       # FastMCP, checked; any FastMCP keyword passes through
cli    = await app.cli(shared=Flags, hooks=verbs.CliHooks(render=...))
asgi   = await app.api(auth=gate, etag=revision, read_only=True)   # opt-in; auth has no default
```

Default view: MCP and CLI on, API off; every verb on every surface unless it names `surfaces=`.

Opt-ins: `app.api(auth=...)` (the HTTP API), `wire`, `hint_for`, `shape`, `surfaces=`, `CliHooks`, `shared`, `lenient`, `cache=False`, `Reply`.

## Surfaces

| surface | on by default | built by | what it is |
|---|---|---|---|
| mcp | yes | `await app.server(**fastmcp)` | the registry, guarded by the wire, argument-error, unknown-tool and error middleware; tags and newlines cleaned from the list |
| cli | yes | `await app.cli(...)` | `<group> <verb> --flags` from the signatures (verb-cli); starts without importing FastMCP unless a registry exists |
| api | no | `await app.api(auth=...)` | OpenAPI 3.1 + Starlette routes; a flat-scalar read is `GET` with `ETag`/304 and `Cache-Control: private, no-cache`, all else JSON `POST`; failures are `application/problem+json` |

A verb picks surfaces with `surfaces=("mcp", "cli")`; the set is open (`App(surfaces=("spoke",))`, read with `app.tools(surface="spoke")`).
A tag outside the built-ins and the declared ones fails the build. `include(Owner)` also takes a class (signature-only tools for
`--help`; give `CliHooks.call` to run them).

## The committed contract

`verbs.contract` takes what a front end and the backend commit from the running app: the served OpenAPI document and one real
reply per call, over a throwaway store. The project writes its calls and arguments; the mechanism is here.

```python
from verbs.contract import dumps, session, steady, write_samples

async with session(await app.api(auth=..., read_only=True)) as http:
    samples = await http.replies({"find": {"text": "rollout", "limit": 5}, "read": {"ref": "project/acme"}})
    withheld = await http.refusal("read", {"ref": "person/ada"}, status=403)
    document = http.openapi()                         # info.version is "0"
write_samples(contract_dir, steady(samples | {"read_withheld": withheld}, roots=[tmp]))
```

A flat read goes by `GET`, the rest by `POST`, as the document says. A call the API refuses raises `ContractError`, so a stale
argument table cannot commit an error as a reply. For an OpenAPI whose replies leave out empty values, run
`lean_wire.lean_openapi(document)` on the copy first.

## Policy is a parameter, mechanism is the package

| what an app decides | where | default |
|---|---|---|
| error to wire: trace id, logger, defect text, rendered text | `App(wire=ErrorWire(...))`, public as `app.wire` | defect hides the exception text, fresh trace id |
| hint on a bad or unknown argument | `App(hint_for=(tool, argument) -> str or None)` | none; message says what the tool takes, `details={tool, argument, takes}` |
| reshape or drop a tool | `App(shape=tool -> tool or None)`, `verbs.drop_params(tool, *names)` | none |
| one verb without a revision ETag | `verbs.read(cache=False)` | revision ETag |
| API mount | `api(read_only=, shape=, middleware=, prefix=, fallback=, same_origin=)`, `api_server()`, `openapi()` | all verbs, `/v1` |
| CLI run, print, exit | `CliHooks(call=, render=, exit_for=, render_error=, exit_codes=, defect_exit=)` | JSON; the error's `cli_exit_code`, else 1 |
| CLI shape | `cli(shared=, description=, epilog=, aliases=, commands=, command_docs=, lenient=)` | none |
| result and exit code together | a verb returns `verbs.Reply(value, exit_code=)` (CLI only), or `verbs.Outcome(exit_code=, output=)` (every surface) | exit 0 |
| options every verb takes (`--repo`, `--rev`) | `cli(shared=Cls)`, `server(shared=Cls)`; an instance pins them; `verbs.shared()` in the verb | none |
| per-surface behaviour | `verbs.surface()` inside a verb; `Annotated[T, verbs.Only("cli")]` on a parameter | one behaviour |

A sync verb is run in a thread on MCP and the API (on the CLI it runs where it is called). `build_cli()` and `build_server()` are the non-async builders. A failure in the API answers its `http_status` (typed) or `500` with a trace id (untyped).
`verbs.lint` (`python -m verbs.lint <dir>`) fails on a raw `.tool(`, `add_tool(`, `from_function(` and on any `.registry` access; `# verbs: raw <reason>` on the line waives it. At run time the registry holds only what `add` or `include` declared: `ForeignToolError` otherwise.
`App.feedback(endpoint=, api_key=, group=, surfaces=, service_name=)` adds the fixed `report_feedback` verb.

## API rules (unchanged from 0.2)

- A read-only tool with only flat scalar parameters is `GET /v1/<tool>?arg=...`; every other tool is `POST` with a JSON object.
- A flat read also answers `POST` for an input over `MAX_QUERY` characters (a longer query is `414`).
- One operation per `typing.get_overloads` overload: `<tool>`, `<tool>_2`, ...; a wrapper must use `functools.wraps`.
- `ETag` hashes the revision and the request; `If-None-Match` equal to it answers `304` before any tool runs.
- A `POST` with a foreign `Origin` is `403 cross_origin`. `ctx.elicit` has no one to ask over HTTP: `501 elicitation_unavailable`.
- The document is byte-deterministic; a tool needs a return annotation.

`import verbs` imports neither FastMCP nor Starlette. No consumer app is imported.

## Decisions

Each says what was chosen, why, and what reverses it.

| decision | why | reversal |
|---|---|---|
| `verbs.Outcome(exit_code, output)` is the one return type for a verdict that must reach an agent. CLI: prints `output` as it is (nothing when empty), exits with `exit_code`. MCP and API: both fields; MCP advertises its schema (every other verb has none). `Reply(value, exit_code=)` stays CLI-only and wins on the CLI when both are given | an agent cannot see a process exit code; a script cannot parse JSON out of text. One value for both readers, no second result shape per app. The schema is the contract an agent reads (0 clean, 1 findings), so it is the only one worth its bytes | a verb that wants a different MCP shape returns its own model and sets `CliHooks(render=, exit_for=)`; drop `Outcome` when no app uses it |
| `shared` reaches MCP. A class: its dataclass fields are optional arguments of every tool, and the call builds the instance. An instance: the server fixes the options, tools do not take them, a call that sends one is refused (`strict_input_validation=True`). Either way `verbs.shared()` answers inside the verb, as on the CLI | one declaration of the options every verb takes (`--repo`, `--rev`), instead of the same two parameters on 24 verbs; a pinned server is one line, not a `shape` that drops and a wrapper that refuses | a verb that wants a parameter on one surface only declares it with `Annotated[T, verbs.Only("mcp")]`; a name that clashes with a verb parameter is refused at build, never merged |
| a shared option given twice on a command line: the first one wins (before the command beats after it) | the order `verb-cli` parses in: the global flags are read first and the command's own copy is not allowed to overwrite them (a pinned test says so) | none yet; reverse in `verb-cli` if an app needs last-wins |
| a flag that takes several words (`--cards a b`) is `Annotated[list[T], verb_cli.MANY]`, a positional list is `POSITIONAL`; each is one JSON array on MCP | `nargs="+"` on an option reads differently from a repeat (`--cards a --cards b`) and a hand-written CLI has both; the marker says which | none; a repeat alone stays the default for a list option |
| a sync verb runs in a thread on MCP and the API, and in the caller's thread on the CLI | the CLI is one call in one process; a thread there buys nothing and loses the process's streams | `Cli.run` may thread it if a verb blocks a CLI that serves something else |
| the CLI is built with `build_cli()` where no event loop exists (a test, a composition root); `Cli.run` stays async | a sync caller wraps one call in `asyncio.run`; a second sync run would hide a nested-loop error | add `Cli.run_sync` if three callers wrap it the same way |
