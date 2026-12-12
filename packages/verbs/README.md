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
| CLI shape | `cli(shared=, description=, epilog=, aliases=, commands=, lenient=)` | none |
| result and exit code together | a verb returns `verbs.Reply(value, exit_code=)` | exit 0 |
| per-surface behaviour | `verbs.surface()` inside a verb; `Annotated[T, verbs.Only("cli")]` on a parameter | one behaviour |

A sync verb is run in a thread. A failure in the API answers its `http_status` (typed) or `500` with a trace id (untyped).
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
