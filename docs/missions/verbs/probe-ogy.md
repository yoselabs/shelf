# Probe: what ogy needs that `verbs` 0.2.0 does not give

Read-only probe, 2026-12-02. ogy = shallow clone of `github.com/yoselabs/ogy` (v0.1.0) in the session scratchpad (`.../scratchpad/ogy`). Nothing in ogy was edited.
Read: ogy `pyproject.toml`, `src/ogy/{cli,commands,verdict,mcp_server,entry,serve_options,ops(head),wire(head)}.py`, `src/ogy/web/*.py`, `tests/test_mcp.py`, `tests/contracts/*`, README (MCP and board sections), AGENTS.md. Not read line by line: the 20 `ops` bodies, `render.py`, the UI source beyond its fetch calls, the evals.
Compared against the other probes: gaps they list are not repeated, only marked "also ogy".
Probe scripts (shelf venv, worktree `verbs` and `verb-cli` as they stand, which includes another session's uncommitted `verb-cli` change: repeatable `list[scalar]` flags): `.../scratchpad/ogyprobe/probe.py`, `probe2.py`, `probe3.py`. ogy's own tests were NOT run.

Paths: `O:` = ogy `src/ogy/`, `T:` = ogy `tests/`.

## 0. Findings that change the plan

| # | finding | evidence |
|---|---|---|
| 1 | ogy has no `a2effect` at all (not in `pyproject.toml`, not in `uv.lock`). Its errors are `RefusalError(reasons: list[str])` with `verdict` 2/3/4 (`O:verdict.py:16-47`). Adopting `verbs` adds `a2effect>=0.3` and turns three exit codes and a list-of-reasons message into `AppError` subclasses. Probe: `class NotFound(AppError): kind="input"; code="not_found"; cli_exit_code=4` exits 4 on the CLI, and its plain message reaches MCP as the text. So 2/3/4 are expressible; a reasons LIST is not (message is one string). | probe CLI `show a/nope` -> exit 4, stderr `no entry a/nope` |
| 2 | **`ErrorWire.guard` awaits the tool, so a SYNC verb answers `internal_error` on MCP.** Every ogy operation is sync (`O:ops.py`, 26 `run_*`). On the CLI and the API a sync verb works; on the MCP surface it fails with `TypeError: object str can't be used in 'await' expression` and the agent sees `internal error; trace_id=...`. Docstring says "wrap an async tool function", so it is by design, but nothing refuses a sync verb at declaration. Also a2kay and a2web verbs are async, which is why neither probe hit it. | `verbs/_wire.py:131-134`; probe: `show` ok -> `internal_error`, `find`, `check`, `answer` the same; `show a/nope` worked only because the raise came before the `await` |
| 3 | `*args` verbs cannot exist: FastMCP refuses them (`ValueError: Functions with *args are not supported as tools`), and verb-cli's variadic positional needs exactly `*args`. The other route, `words: Annotated[list[str], POSITIONAL]`, makes ONE positional that holds a JSON string: `find a b` -> `unrecognized arguments: b`; `find '["a","b"]'` hands the verb the STRING `'["a","b"]'` (not even decoded). ogy has three variadic positionals: `find words*`, `put records*`, `hook hook_args*` (`O:cli.py:82,218,193`). | probe CLI; `probe3.py`; `probe2.py` prints `kwargs_of -> {'words': '["a","b"]'}` |
| 4 | The CLI contract is pinned by 104 `cli.run(argv)` calls in 16 test files, 87 of them `run(["--repo", ..., "--rev", ".", "check"])`: the global flags go BEFORE the command. verbs' CLI puts a verb's parameters after the verb only. Every one of these tests, `AGENTS.md`, the hook config and 63 lines mentioning `ogy ` in three skills depend on argv shape. | `rg '"--repo"' T:` = 96, `run(["--repo"` = 87; `O:cli.py:307-319` (globals on the top parser and each command, `UNSET` so a later one does not overwrite) |
| 5 | Declaring a verb imports FastMCP and Starlette: first `@verbs.read` took 536 ms in the probe (`verbs._declare._verb` imports `fastmcp.tools`), `import verbs` alone 9 ms, `import verb_cli` 35 ms. ogy's CLI today imports only `verb_cli` (`O:cli.py:8`) and an import-linter contract forbids `fastmcp` outside `ogy.mcp_server` (`pyproject.toml` contract 1). `ogy hook` is the command Git hooks run (whether this repo's own `.pre-commit-config.yaml` calls it was not checked). | probe `import verbs` vs first decoration; `pyproject.toml` `[[tool.importlinter.contracts]]` |
| 6 | The MCP result today is `{"exit_code": int, "output": str}` (argparse-mcp `Result`, `structuredContent`), and the tool-list snapshot pins `outputSchema`. A verb returning `str` gives text content and NO structured result (`output_schema=None` in `server()`), and `{"text":[...]}` over the API (probe `GET /v1/show` -> `{"text":["address\t..."]}`). Agents lose `exit_code` (0 vs 1 findings is the signal of `check`, `work`, `reply`). | `argparse_mcp` `Result`; `T:test_mcp.py:60-63`; probe API `GET /v1/check` -> `{"text":["problem\tpath..."]}` |

## 1. Inventory: every ogy entry point

### 1.1 CLI (argparse tree, one level, 24 commands)

Depth is group-less: `ogy <command> [args]`, no sub-commands deeper than one. So `group=None` for all, no `UngroupedToolError` risk (no `<group>_` names).

Names, flags, help, hints, exit codes today:

| thing | produced by | file:line |
|---|---|---|
| command names, help line, description (`about. detail`) | `_verb(commands, name, about, detail)`; description doubles as the MCP tool description | `O:cli.py:48-52` |
| global flags `--repo --rev --ontology` on the top parser AND on every command (`default=UNSET` on commands) | `_globals` | `O:cli.py:30-45`, `:313` |
| flags | `add_argument`: 85 `add_argument`/`_verb(` lines. Kinds used: positional (`address`), optional positional `nargs="?"` (`area`), variadic positional `nargs="*"` (`words`, `records`, `hook_args`), `store_true` (10), `choices` (`--state`, `--from`, `hook name`), `type=int`, `type=Path`, `required=True` (`--why`, `--seen`, `--said`, `--where`), `dest=` (`--from` -> `source`), `allow_abbrev=False` | `O:cli.py:56-305` |
| not used by ogy | mutually exclusive groups, `count` flags, subparser aliases, `type=` custom converters, nested subparsers, `append` | grep: none |
| exit codes | `Verdict` IntEnum: OK 0, FINDINGS 1 (command ran and found something: `check`, `work`, a `reply` with an item refused), USAGE 2, REFUSED 3, NOT_FOUND 4. Output lines go to stdout below 2, stderr from 2 | `O:verdict.py:6-13`, `O:cli.py:379-383` |
| per-command handler | `HANDLERS` dict, each `(target, args, *, agent) -> (code, lines)` | `O:commands.py:198-221` |
| "for a person" vs "for an agent" output | the `agent` flag: `render.*` (lines) vs `wire.*` (lean-wire TSV tables, YAML records) | `O:commands.py:30-185`, `O:wire.py` |
| stdin input | `put --file -`, `hook pre-push` (reads pushed refs from stdin) | `O:commands.py:38,152-158` |
| file args | `put --file <path>` kept inside the repo (symlink check); `anchors file` | `O:commands.py:152-158` |
| non-verb commands | `init` (+`--check` doctor), `mcp` (stdio server), `serve` (board + `/mcp/`; also `--out` legacy export), `hook` (Git runs it) | `O:cli.py:97-103,183-193,197-206,332-347` |
| library API | `ogy.ops`: 26 `run_*` returning a typed result with `verdict`; README: "Library: a program such as the task runner ... a library caller needs no exit code". `ogy.cli.run(argv, agent=)` is also the test seam (104 calls) | `O:ops.py:1-3`, README:20,34-35 |

### 1.2 MCP (stdio and HTTP)

| thing | produced by | file:line |
|---|---|---|
| tools | `argparse_mcp.tools_from_parser(cli.parser(), run, usage=2)`: one tool per subcommand; signature from options and positionals; every command's own global flags become params; tool name = command name (single word, flat) | `O:mcp_server.py:171-175` |
| mapping differences from verbs | argparse-mcp reads `parser._actions`: flag -> `bool`, count -> `int`, `choices` -> `Literal`, `nargs` `*`/`+` -> `list`, `dest` -> param name (`--from` is `source`), `type` int/float kept else `str`, help + `(default x)` -> description, required from `required`/nargs. verbs reads the function signature: param name is the wire name (an alias, `Field(alias="from")`, becomes the wire name, probe: MCP takes `from`, rejects `source`), docstring or `description=` is the description, a default makes it optional | `argparse_mcp/tools.py` (blueprint-v0.12.1); probe `answer` |
| tool result | `Result{exit_code, output}`; codes >= 2 raised as `ToolError("\n".join(lines))`; argparse `SystemExit` -> `ToolError(stderr text)` | `O:mcp_server.py:64-72` |
| hints | static table: reads = everything else; `review answer reply` add; `put remove move migrate` overwrite; all `openWorldHint=False` | `O:mcp_server.py:36-37,62-70` |
| not-tools | `NO_TOOL = (mcp, init, hook, serve)` | `O:mcp_server.py:34` |
| extra tools (HTTP only) | `spotlight(action: show|dismiss, title, targets: list[SpotlightTarget], session)` and `sketch(action, title, records: list[dict], decision, option, session)`, hand-built `FunctionTool.from_function` closures over a `SpotlightPort`; descriptions are 600-900 chars | `O:mcp_server.py:112-179` |
| pinned (HTTP) variant | `build(repo, ontology=, spotlight=)`: pops `repo rev ontology file` from every tool's schema AND `required`, refuses them at call time, forces `--rev .`, wraps reads in `reading(Target)`; `FastMCP(..., strict_input_validation=repo is not None)`. `reply` gets `round` made required over MCP | `O:mcp_server.py:46-59,75-90,166-205` |
| call lock | `_CALL_LOCK` RLock: argparse-mcp redirects `sys.stderr` per call | `O:mcp_server.py:47,59` |
| transports | stdio: `build().run("stdio")`; HTTP: `build(repo, ...).http_app(path="/mcp/", json_response=True, stateless_http=True)` mounted at `/` of a Starlette app, lifespan = `mcp.lifespan` | `O:mcp_server.py:213-215`, `O:web/serve.py:50-54` |
| auth | none, loopback only, README says so ("Local only, no authentication") | README:231-233 |
| tests that pin the surface | snapshot `T:contracts/ogy.snapshot.json` (56,372 B, `_meta.fastmcp.tags: []`), size budget 60,000 B, four hints on every tool, `openWorldHint=False`, every inputSchema closed, protocol version pinned, `test_mcp.py` (162 lines: tool set = commands minus 4, global options on every tool, exit 2-4 are tool errors, `reply` requires `round`, file escape, call lock) | `T:contracts/test_tool_list.py:1-66`, `T:test_mcp.py` |

### 1.3 HTTP (Starlette, hand-written, no MCP behind it)

| route | what | file:line |
|---|---|---|
| `GET /api/inspection`, `/api/standing`, `/api/version` | cached JSON, ETag = digest(version + path), `Cache-Control: private, no-cache`, 304 | `O:web/api.py:41-62,86-88` |
| `GET /api/entry/{address:path}` | one entry; the address HAS slashes (`product/app/actor/member`); 404 `{"error": "entry not found"}` | `O:web/api.py:63-71,89` |
| `POST /api/answer`, `/api/reply` | board writes: body `{version, said, note, decision, option | text, round}`; same `ops.run_answer`/`run_reply` as the CLI, but the optimistic-lock `version` replaces `--seen`, `where` is a per-process token, 409 on version conflict, 400 `{"error": [lines]}` on refusal; `reply` answers 400 when something was refused and nothing changed | `O:web/answers.py:70-122` |
| `GET /api/events` | Server-Sent Events stream (`StreamingResponse`) | `O:web/spotlight.py:203-206,216` |
| `GET /api/spotlight`, `POST /api/spotlight/dismiss`, `POST /api/sketch/dismiss` | board state | `O:web/spotlight.py:210-219` |
| `/`, `/icon.svg`, `/assets/*`, SPA fallback | static React bundle (`ui/` built into `src/ogy/web/static`) | `O:web/api.py:73-94` |
| `GET /healthz` | `{"ready": true}` | `O:web/serve.py:46-47` |
| errors | one handler: `RefusalError` -> 400 `{"error": [lines]}`, `no-store` | `O:web/api.py:97-100`, `serve.py:54` |
| UI | `ui/src/api/client.ts` calls `/api/*` with `fetch` and `EventSource("/api/events")`, valibot schemas per path | `ui/src/api/client.ts:40,73,108` |

Skills (`skills/elicit`, `skills/ogy-build`, `skills/ogy-capture`): Markdown only, 63 lines mentioning `ogy `, no code; they pin the CLI argv shape, not the MCP names. `.mcp.json` runs `python -I -m ogy mcp` (`O:init.py:41,142` writes it into consumer repos as `uvx ... ogy mcp`).

## 2. What `verbs` would replace, what ogy deletes

Counts are `wc -l` on the checkout; "deletes" assumes the gaps in section 3 are closed, else less.

| ogy code | lines | verbs replaces | ogy deletes | what the count hides |
|---|---|---|---|---|
| `O:cli.py` parser tree (`_reads/_asks/_writes/_answers/_verb/_globals/parser`) | 19-319 = 301 | `App.cli()` + signature -> flags | the 85 `add_argument` plumbing lines, `UNSET`, `Adder`, `parser()`; ~90 lines | the ~200 lines of help text stay: they move into docstrings and `description=`. The parser tree becomes 22 typed function signatures, about the same size. |
| `O:cli.py` dispatch/run/main/_server | 322-383 = 62 | `Cli.run` | `dispatch`, `run`, `main` wrapper, ~45 lines | `init`, `mcp`, `serve`, `hook` still need a non-verb path (gap G9). |
| `O:commands.py` | 221 | the verb bodies | `Handler`, `HANDLERS`, `args.x` unpacking, ~40 lines | the handler bodies stay, they become verb bodies; the `agent` branching is the problem (G2). |
| `O:mcp_server.py` generation (`_run`, `_pinned_run`, `_guarded`, `annotations`, `NO_TOOL`, `WRITES_*`, `build` loop) | ~120 of 215 | `App.server()`, `read`/`write` hints at the declaration | ~110 lines; the `WRITES_*` sets become 22 decorators | spotlight/sketch tools (~100 lines) stay as verbs on a port class. The pinned variant and the lock stay unless G5 and G8 land. |
| `O:entry.py`, `O:serve_options.py`, `O:__main__.py` | 28 | n/a | 0 | stay. |
| `O:web/*` (api, answers, spotlight routes, cache, serve, reach, standing, zero, sketch) | 1,070 | `App.api()` could serve GET/POST of verbs | 0 to ~150 (answers, three cached reads) | The UI contract is `/api/*` with `{"error": [lines]}` bodies, SSE and a version-conflict 409: not a verbs shape. See G10. |
| `T:test_mcp.py`, `T:contracts/test_tool_list.py`, snapshot | 162 + 66 + 56 KB | `verbs.testing`, `verb_cli.testing.assert_help_tree` | rewrite, not delete | 104 `cli.run(argv)` call sites in 16 test files and 87 argv-with-`--repo`-first. |
| `pyproject.toml` | - | - | `argparse-mcp` dep, five `argparse._*` banned-api lines, the `argparse_mcp` forbidden-module entry | adds `verbs`, `a2effect`, bumps `verb-cli` 0.3.0 -> 0.4.0 (the pin predates `GroupedCli`). |

Source reduction: about -280 to -300 lines gross (`cli.py` ~135, `commands.py` ~40, `mcp_server.py` ~110), not counting the tests and not net of the `a2effect` error classes (~30 lines for three kinds) and the render/surface shim G2 needs. What the counts do not measure:
- ogy's real cost is the contract, not lines: 63 skill lines naming ogy commands, 104 test calls, `.mcp.json` written into consumer repos, a 56 KB snapshot.
- `render.py` (308) and `wire.py` (169) and `reply.py` (357) stay whole: they are the product's text output.
- Behaviour deltas an installed agent sees: error envelope v2 (a2effect), `output` text vs `{exit_code, output}`, `source` -> `from`, tags in the tool list, `BooleanOptionalAction` adds `--no-<flag>` to ten flags, `-h` text, argument-error wording (`address: Missing required argument`, `show has no argument 'colour'` plus a "reconnect" hint).
- ogy runs every operation synchronously under a process lock (`process-lock`); wrapping in `async def` would block the loop, wrapping in a thread needs the lock audited. Not examined.

## 3. Gaps, with the probe evidence

Legend: G = generic (another app would write nearly the same). O = ogy-specific. `also` = already in a2kay/a2web probe.

### G1. Sync verbs do not work on the MCP surface (new, bug-shaped)
`ErrorWire.guard` is `async def _guarded` and `await fn(**kwargs)` (`_wire.py:131-134`). A sync `def` verb declared with `verbs.read` loads, shows in the tool list, and every call answers `internal_error` (probe: `show`, `find`, `answer`, `check`). CLI and API accept sync (`inspect.isawaitable`, FastMCP's sync-in-thread). Proposed: `guard` runs a sync fn through `anyio.to_thread` (FastMCP's own behaviour), or `App.add` refuses a non-coroutine function with a message. Generic: the README promises "a function".

### G2. One reply per verb, but ogy renders per surface (new; extends a2kay N13 "no Cli render hook")
`agent=True` (MCP) returns lean-wire TSV tables and YAML records, `agent=False` (CLI) returns lines for a person, in 14 of 22 handlers (`O:commands.py:30-185`, `wire.py` vs `render.py`). verbs hands one value to all surfaces: the CLI prints JSON (or a str as is), MCP gets the same value. A verb cannot know which surface called it. Over the API a str comes out as `{"text":["..."]}` (probe), not the value. Also `put --file -` is refused only for agents (`O:commands.py:152`), `reply --round` is optional on the CLI and required over MCP (`O:mcp_server.py:166-169`): behaviour and SCHEMA differ per surface. Generic (a2kay `render`, a2web TSV middleware). Proposed: `verbs.surface()` (a contextvar set by each adapter: `"cli" | "mcp" | "api"`) so a verb returns what the surface needs, plus per-surface parameter visibility: `Annotated[..., verbs.Only("cli")]` hides a parameter from the other surfaces' schema and refuses it there.

### G3. Exit code beside a successful result (also a2web `health`; a2kay `exit_for`)
`check`, `work` and a `reply` with a refused item EXIT 1 and print their table (`O:cli.py:382` prints below code 2 on stdout). The pre-commit/pre-push gate and `ogy hook` rely on it (`O:commands.py:37-42`). `Cli.run` returns 0 on any value (`_cli.py:39`; probe `check` -> exit 0). A typed error cannot carry it: it goes to stderr and drops the table. Over MCP the same verdict is `exit_code` in the structured result (finding 6). Proposed: `verbs.Reply(value, exit_code=0)`; CLI prints the value and exits with the code, MCP returns the value (`structuredContent.exit_code` kept), API answers 200 with the code in a header or the body. One shape for a2web's `Exit(code, value)`.

### G4. Positionals: variadic and lists (new; finding 3)
`find words*`, `put records*`, `hook hook_args*`. `*words` fails on MCP; `list[str]` positional is a JSON string on the CLI. AGENTS.md and the skills teach `ogy find <word> <word>` and `ogy put '<yaml>' '<yaml>'`. Generic. Proposed: verb-cli accepts `Annotated[list[str], POSITIONAL]` as `nargs="*"` (MCP keeps `list[str]`); the repeatable-flag work in the worktree already carries `FlagSpec.repeat`, extend it to positionals.

### G5. Global flags before the command, shared across verbs (also a2kay "CLI shared options")
`--repo --rev --ontology` accepted before or after the command, defaults resolved against `ogy.yml` (`target_of`, `O:cli.py:326-329`), present on all 22 commands and 22 MCP tools. 87 tests call `["--repo", x, "--rev", ".", "cmd"]`. verb-cli's `VerbCli(shared=)` covers flags AFTER the command and `GroupedCli`/`App.cli()` do not forward it (a2kay's gap). ogy needs it BEFORE as well. Proposed: `App.cli(shared=Target-like dataclass, before=True)`; the verb receives the built instance (verb-cli already does that for a parameter annotated with the shared class), MCP params from the same dataclass.

### G6. Pinned MCP variant: drop parameters and refuse them; per-build FastMCP kwargs (also a2kay `drop_params`, a2web kwargs)
The HTTP server strips `repo rev ontology file` from every schema and from `required`, refuses them at call time, forces `rev="."` and sets `strict_input_validation=True` (`O:mcp_server.py:46-59,75-90,196-205`). `shape` can edit the schema but not refuse (a2kay probe); `App.server()` takes no `strict_input_validation`. `ErrorWire.guard(drop_params=)` exists (`_wire.py:107-134`) and is not reachable from `shape`. Two servers from one registry: `build_app(repo=None|Path)` makes two `App`s, which works. Proposed: `App.server(drop=frozenset, **fastmcp_kwargs)`.

### G7. Result shape is text plus a code (new; finding 6)
ogy's contract to agents is `{exit_code, output}` where `output` is one text block. Declaring `-> str` gives text content only; `-> Reply` (G3) fixes it. Also `outputSchema` is dropped by `server()` (a2web finding), so the snapshot loses `outputSchema` and `structuredContent` (today every tool has it). Generic.

### G8. No place for the call lock; sync under an event loop
`_CALL_LOCK` exists because argparse-mcp swaps `sys.stderr` (`O:mcp_server.py:56-59`). With verbs there is no capture, so the lock can go; the repo write lock (`process-lock`) stays in `ops`. Needs a decision on G1 (thread or loop). Not a verbs gap, a migration note.

### G9. Non-verb commands: `init`, `mcp`, `serve`, `hook` (also a2web `Cli.add_command`, a2kay own commands)
`mcp` and `serve` start servers (blocking, own loop), `hook pre-push` reads stdin, `init` writes files. Evidence: `O:cli.py:332-347`. `surfaces=("cli",)` covers `init` and `hook` (probe: `init` listed on the CLI, absent from MCP and `/v1`). `mcp` and `serve` need `Cli.add_command(name, fn)` before the loop. Generic, same as a2web.

### G10. HTTP: the board's `/api/*` is not `/v1/<verb>`
What verbs gives: `GET|POST /v1/<verb>`, `application/problem+json`, `openapi.json`, flat-scalar GET (probe: `find` with a list -> `GET` answers 405 `method_not_allowed`, POST only). What the UI needs: `/api/entry/{address:path}` (slashes in a path parameter), `/api/inspection` cached bytes (`cache.response()` returns pre-encoded JSON), `{"error": [lines]}` bodies parsed by `ui/src/api/client.ts`, a 409 with a re-read protocol, an SSE stream, SPA fallback, static assets, `/healthz`. ogy keeps all of it. What would move is only `answer` and `reply` as `surfaces=("api",)` verbs (two routes, ~100 lines) at the price of renaming `/api/answer` to `/v1/answer` and the error body to problem+json: the UI and its tests change. Verdict: do NOT adopt `App.api()` for the board; keep the Starlette app, and let `App.server()` serve `/mcp/` inside it. Streaming/SSE and long-running output have no verbs shape and no ogy need beyond the board.

### G11. Descriptions with two audiences
ogy's `description` is `about. detail` (a long agent text) and the CLI list line is `about`. verbs uses the docstring first line for the CLI list and the docstring (full) for `-h`, and `description=` for MCP only. Works: put `about` as the docstring first line, the long text in `description=`. Probe: `-h` list printed the docstring first line, `show -h` the whole docstring. `%` in help text hits the verb-cli bug (a2web finding 3); ogy's help strings contain no `%`.

### G12. Declaring verbs imports FastMCP (finding 5; a2kay "fast path")
536 ms on first `@verbs.read` against `verb_cli` 35 ms. `ogy hook` and every CLI call pay it, and ogy's own architecture contract forbids the import outside `ogy.mcp_server`. Proposed: `verbs.read/write` store the stamp without importing fastmcp (apply `fastmcp.tools.tool` at `App.add`), the same lazy rule `import verbs` already keeps.

### G13. Wire names change
- `--from` has dest `source`: with `Field(alias="from")` the MCP parameter is `from` (probe), MCP `source` is refused as `unknown_argument`. A rename for any client that sends `source`.
- Every tool carries `_meta.fastmcp.tags = [surface:*]` (a2kay N2); ogy's snapshot pins `tags: []` and its 60,000 B budget (snapshot 56,372 B, 3.6 KB of headroom, 20 tools x ~56 B of tags = ~1.1 KB).
- `store_true` becomes `BooleanOptionalAction`: `--landing` still works, `--no-landing` appears; help line grows.
- Choices that are computed (`--state` from `STATES.values()`, `O:cli.py:85`) must become a static `Literal`/`Enum`.

### G14. Error shape
Today `RefusalError` -> `ToolError("refused: <reason>\n<reason>")` or plain `no entry ...`. verbs: `{"error": {code, message, hint, retryable, details, envelope_version: "2"}}` plus text. `T:test_mcp.py:79-83` pins text substrings (`no entry product/app/nope/x`, `has no flow to draw`, `no knowledge-base folder docs/kb/`), which survive (probe message = text). Multi-reason refusals (`reasons: list[str]`) have no slot except `details`. Argument errors change wording and add a "reconnect" hint ogy's snapshot test (`wrong_type[1]` contains the name) still passes. Generic only for the list-of-reasons: `AppError(details={"reasons": [...]})`.

## 4. The probe, as run

`probe.py` declared `show`, `find`, `answer`, `check` (positionals, `Literal`, bool, alias `from`, optional global params) and `init` (`surfaces=("cli",)`), on an `App("ogy")` with `group=None`, then `server()`, `cli()`, `api(auth=lambda a: a)`.

| surface | ogy today | verbs result (probe) |
|---|---|---|
| MCP list | `show` requires `address`, params include `repo rev ontology`, `additionalProperties: false`, four hints | same schema and hints; plus `_meta.fastmcp.tags` (surface tags) |
| MCP call `show` | `{exit_code, output}` | `internal_error` (sync verb, G1) |
| MCP call `show a/nope` | `ToolError("no entry ...")` | `is_error`, text `no entry a/nope`, `{"error":{"code":"not_found",...,"envelope_version":"2"}}` |
| MCP missing / unknown arg | ToolError naming the argument | `address: Missing required argument` / `show has no argument 'colour'` + reconnect hint |
| MCP `answer` with `from` / `source` | `source` | `from` accepted, `source` refused |
| CLI `show a/b` | exit 0, lines | exit 0, text |
| CLI `show a/nope` | exit 4, stderr line | exit 4, stderr `no entry a/nope` (works with `cli_exit_code = 4`) |
| CLI `check` (findings) | exit 1 + table on stdout | exit 0 (G3) |
| CLI `find a b` | words `["a","b"]` | `unrecognized arguments: b` (G4) |
| CLI `find '["a","b"]'` | n/a | verb receives the string `'["a","b"]'` |
| CLI `--repo X show a/b` (flag before command) | works | not parseable (G5; verbs puts flags after the verb) |
| CLI `-h` | argparse list, 24 commands | list with docstring first lines; root description `Commands.` (a2kay N9) |
| CLI `--state bad` | `invalid choice` exit 2 | same, exit 2 |
| API `GET /v1/show?address=...` | none (UI uses `/api/entry/...`) | 200 `{"text":["address\t..."]}` (a str is wrapped) |
| API `GET /v1/find?words=a&words=b` | n/a | 405 `method_not_allowed` (a list is POST-only) |
| API `GET /api/entry/a/b` | 200 | 404 `unknown_operation` (not a verbs path) |
| API `POST /v1/answer` | `POST /api/answer` | 200 JSON, no ETag (no `etag=` given), problem+json on refusal |

Not probed: SSE, the pinned server (drop-and-refuse already confirmed by the a2kay probe), `Cli.run` with a `--repo`-first argv under a shim, performance of async-wrapped sync ops, the real ogy test suite.

## 5. Final table

| gap | evidence | generic or ogy-specific | proposed verbs shape |
|---|---|---|---|
| Sync verb answers `internal_error` on MCP | `_wire.py:131-134`; probe all four verbs | generic (bug) | `guard` runs a sync fn in a thread; or `App.add` refuses it with a message |
| Verb cannot know its surface; ogy renders tables (MCP) vs lines (CLI), and `--file -` / `round` differ by surface | `O:commands.py:30-185,152`, `O:mcp_server.py:166-169`; probe `GET /v1/show` returns `{"text":[..]}` | generic (a2kay `render`, a2web TSV) | `verbs.surface()` contextvar plus `Annotated[T, verbs.Only("cli")]` for per-surface parameters |
| Exit code 1 with a printed result (findings) | `O:verdict.py:10`, `O:cli.py:382`, `O:commands.py:37`; probe `check` exit 0 | generic (also a2web `health`, a2kay `exit_for`) | `verbs.Reply(value, exit_code=0)`; MCP keeps `exit_code` in structured content |
| Variadic and list positionals (`find words*`, `put records*`) | `O:cli.py:82,218,193`; probe `find a b` fails; `*args` refused by FastMCP | generic | verb-cli: `Annotated[list[str], POSITIONAL]` -> `nargs="*"` |
| Global flags before the command, on all verbs, with `ogy.yml` defaults | `O:cli.py:30-52,313,326`; 87 test argv start `--repo`; `GroupedCli` has no `shared` | generic (also a2kay) | `App.cli(shared=cls, before=True)`; verb receives the built instance |
| Pinned MCP: drop and refuse params, `strict_input_validation` | `O:mcp_server.py:46-59,75-90,196-205`; `App.server()` takes no kwargs | generic (also a2kay, a2web) | `App.server(drop=..., **fastmcp_kwargs)` |
| Result is `{exit_code, output}`, `outputSchema` pinned | `T:test_mcp.py:60-63`; snapshot | generic | same `Reply`; keep `output_schema` when a return type is a model |
| `init/mcp/serve/hook` outside the registry; stdin hook | `O:cli.py:332-347`, `O:commands.py:38` | generic (also a2web) | `Cli.add_command(name, fn)`; `surfaces=("cli",)` covers `init` and `hook` already |
| Board HTTP: `/api/*`, path param with slashes, `{"error":[lines]}`, 409, SSE, SPA | `O:web/api.py:63-100`, `answers.py`, `spotlight.py:203-219`, `ui/src/api/client.ts:40,73` | ogy-specific | none: keep the Starlette app; mount `await app.server()` at `/mcp/` |
| Declaring a verb imports FastMCP (536 ms) | probe; `pyproject.toml` import-linter contract 1 | generic (also a2kay fast path) | `read`/`write` defer `fastmcp.tools.tool` to `App.add` |
| `a2effect` not a dependency; `RefusalError.reasons` is a list; 3 and 4 exit codes | `pyproject.toml`, `O:verdict.py:16-47` | ogy-specific migration | none; `AppError` subclasses with `cli_exit_code = 3/4`, reasons in `details` (probe: works) |
| `Field(alias="from")` renames the MCP param `source` -> `from` | probe `answer` | ogy-specific | none; owner decision on the rename |
| Tags in the tool list break the snapshot | snapshot `_meta.fastmcp.tags: []`, 60,000 B budget | generic (also a2kay N2) | strip internal tags on the advertised copy |
| `-h` root `Commands.`, no root epilog | probe | generic (a2kay N9) | `App.cli(description=, epilog=)` |

## 6. The five that would block adoption

1. **Exit code beside a result (G3).** `check`/`work`/`reply` exit 1 with a table on stdout is the gate contract (`ogy hook`, pre-commit, pre-push, task runner). verbs can only exit non-zero with the table lost to stderr.
2. **Per-surface rendering and parameters (G2).** 14 handlers answer a table for agents and lines for people; `round` is required on one surface and optional on the other; `--file -` is refused on one. A verb has no way to see its surface, so ogy would keep `agent=` plumbing and a parallel parser anyway.
3. **Variadic positionals (G4).** `ogy find a b` and `ogy put '<yaml>' '<yaml>'` are how skills and AGENTS.md drive ogy; the verbs route turns them into one JSON string.
4. **Global flags before the command (G5) plus the pinned MCP build (G6).** 87 test argv and the hook config put `--repo` first; the HTTP server must drop and refuse four parameters and run strict validation.
5. **Sync verbs on MCP (G1).** Every ogy operation is sync and fails on the MCP surface today. Small fix, but nothing works until it lands, and it was invisible to the async-only a2kay and a2web.

Near-blockers, not ranked: FastMCP import at declaration (G12, +536 ms on every CLI and hook run and a broken architecture contract), `{exit_code, output}` result shape (G7), non-verb commands (G9).
