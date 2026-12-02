# verbs: one server-side package for MCP + CLI + API from one FastMCP registry

Status: APPROVED by the owner 2026-12-02 (all five open points). Epic `shelf-siac`. Build in progress; corrections after approval are in section 8. Written 2026-12-02 by the session started from `local_388204b1`.
Builds on `docs/missions/verbs/design.md` (path E, in worktree `cr-pieces-ec4aa1`, not on main) and the deferred epic `shelf-xu03`.

## Why (decides every trade-off below)
Sameness across apps is the goal. A thin a2kay is a side effect. Test for any piece of code: would a second app write nearly the same? Yes → shelf. a2kay's domain (vault, entities, search, ontology, audit) stays.

Evidence that a second app already writes it, today, differently:

| thing | a2kay | a2web (`~/Workspaces/a2web/src/a2web`) | same behaviour? |
|---|---|---|---|
| tool hints | `Hints` + `@read/@write` markers (`routers/_base.py`) | hand-written `ToolAnnotations(**_READ_ANNOTATIONS)` per `mcp.tool` | no: a2web can forget one, nothing fails |
| CLI | argparse via `verb-cli` (flags, JSON flag, `--no-x`) | Typer, 343-line derivation `cli.py` ("a2web owns the derivation now") | no: different flag rules, different help |
| error to wire | `mcp-arg-errors` `ErrorWire` | own `error_wire.py` (120 lines: `guard_tool`, `TypedErrorEnvelopeMiddleware`) | no |
| schema trim, unknown-tool message | `server.py` | none | no |
| API | `mcp-http` | none | n/a |

## 1. Census (grep of every git repo under `~/Workspaces`, `.py`/`.toml`/`.feature`, 2026-12-02; shelf's own packages from this worktree)

Not measured: a2kay on `origin/main` (a2kay's local checkout is a stale branch; `server.py` on origin/main has 4 `mcp_http` hits, so PR 162 is merged). Uninstalled use (scripts outside git, other machines) is invisible to this count. "Import" means a `from x import`/`import x` line, not a comment or doc mention.

| package | lines | importers outside itself | verdict | reason |
|---|---|---|---|---|
| `argparse-mcp` | 151 | none (only its own catalog entry and ledger) | ❌ ditch | zero consumers; a second way to make an MCP tool, against "one way" |
| `mcp-result-wire` | 213 | none (only a comment in `mcp-arg-errors`; a2kay wrote its own `LeanReplyMiddleware`; a2web uses `lean-wire` directly) | ❌ ditch | built per-tool registries "not framework metadata"; both apps chose not to adopt it. Failed the "wins" test |
| `mcp-arg-errors` | 269 | a2kay (`mcp/server.py`) only; a2web hand-rolls the same | ✅ fold into `verbs` | both apps need it; a2web wrote its own copy, so it is the same code |
| `mcp-feedback` | 243 | a2web only (a2kay has its own feedback verb that stores into the vault) | ✅ fold into `verbs` (v0.2) | a fixed `report_feedback` tool is a verb every app should have identically; a2kay keeps its own vault-storing feedback verb |
| `mcp-http` | ~690 (not on main) | a2kay `origin/main` only | ✅ merge into `verbs` (its API half) | never released as its own thing on main; one registry, one package |
| `verb-cli` | 437 | a2kay; shelf `any-speech`, `coupling-report`, `task-spec`, `test-lineage` (no MCP in those four) | ✅ keep, `verbs` depends on it | merging into `verbs` would force `fastmcp` onto four plain CLIs. Owner leaned merge: refused, with this reason |
| `asgi-token-gate` | 138 | a2kay, voicebox, shelf `any-local-service`, `mcp-http` | ✅ keep | auth, not verbs; `verbs` takes any ASGI guard |
| `a2effect` | 1164 | a2kay, a2web, a2kit (sunset), `mcp-http` | ✅ keep | the shared error vocabulary; gains `http_status` (done) |
| `lean-wire` | 240 | a2kay, a2web, shelf `page-tsv` | ✅ keep | wire encoding used below `verbs` too |
| `mcp-call` | 238 | a2kay, a2kit (sunset) | ✅ keep | client; httpx-only on purpose (no `fastmcp` import in a short-lived CLI) |
| `mcp-bridge` | 100 | a2kay | ✅ keep, untested for merge | single consumer; no evidence yet of a second |
| `mcp-clients` | 119 | a2kay | ✅ keep, untested for merge | single consumer. a2web `cli.py:279` `_register_operational_commands` looks like the same install/doctor code: check in phase 2 before judging |
| `mcp-steps` | 150 | a2kay tests | ✅ keep | test steps; `verbs`' parity test can use it |

Result: 13 packages in this story → 9 (`verbs` new; 5 leave: `argparse-mcp`, `mcp-result-wire`, `mcp-arg-errors`, `mcp-feedback`, `mcp-http`). Old tags stay; a leaving package is removed in one change, with no final release and no shim (owner, 2026-12-02: no deprecation, only removal, constitution Article III). The `mcp-tool` package that `shelf-xu03` proposed is not created: the typed decorator and the check live in `verbs`.

## 2. The shape of `verbs`

One import, one path. A second app writes only its verbs and one build call.

```python
import verbs

app = verbs.App("a2web", version=__version__, instructions="...")

@app.read(open_world=True, title="Query a Web Page")             # all four hints set by construction
async def query(url: Annotated[str, Field(description="...")]) -> Page: ...

@app.write(destructive=False, idempotent=True, open_world=False)  # keyword-only, no defaults
async def save(...): ...

server = app.server()          # FastMCP, checked. Add app-only middleware on it with server.add_middleware(...)
cli    = app.cli()             # argparse tree built by verb-cli: <group> <verb> --flags
asgi   = await app.api(auth=gate, etag=revision)   # opt-in; auth has no default
```

Methods on routers (a2kay): `@verbs.read`/`@verbs.write` are also usable bare on a method (stamp only, function returned unchanged); `app.include(router, group="entity")` (`group` has no default; `group=None` says flat) collects stamped methods. `group` is the CLI's first word; MCP name is the verb name or `name=`.

What `verbs` does, once, for every app:

| job | source today | note |
|---|---|---|
| typed decorators with the four flags required | new (from `shelf-xu03`) | `read_only` contradicted by `destructive=True` is a type error (Literal overloads, pyrefly) |
| build-time check: any registered tool without all four hints fails the build | new | inspects `server.list_tools()`, so a raw `mcp.tool` is caught. Runs inside `app.server()`, `app.cli()`, `app.api()`: no surface skips it |
| error wire: any raise → `is_error` result with the typed envelope; untyped → defect with trace id | `mcp-arg-errors` | a2web's `guard_tool` and middleware go |
| argument errors: names the argument; unknown tool or argument names the ones that exist, hints a stale tool list | `mcp-arg-errors` + a2kay `UnknownToolMiddleware`, `_argument_result` | a2kay's `_INSTEAD` table and the `sensitive` shape suffix stay in a2kay as one hook: `hint_for(tool, argument)` |
| schema trim (`_without_null_defaults`, `_open_nested`, `_is_implied`) | a2kay `server.py` | always on: it is the wire every app should share |
| API: read-only with flat scalar params = `GET` + ETag/304 + `Cache-Control: private, no-cache`; all else JSON `POST`; `problem+json`; 409 on `version` conflict | `mcp-http` 0.1.2 | unchanged mapping, moved in |
| elicitation off MCP | `mcp-http` | `consent_unavailable` per call, no capability layers |
| CLI: tree from the registry, flags from the signature, one JSON flag for non-scalars, `forgive` spellings, exit code from the error kind, output rendering | `verb-cli` + a2kay `cli/flags.py`, `render.py`, `verbs.py` | a2web's Typer derivation goes: one CLI engine |
| testing: golden of tools, hints, CLI help tree and routes; parity across surfaces; stale-304; query round-trip; degradation | `mcp-http` `testing_*` + `verb_cli.testing` | each app commits its own golden; the checks are shared |

**Hook budget.** One shaping hook per verb, `shape(verb) -> verb` (drop parameters, rewrite the description): a2kay needs it for sensitivity and off-host paths. Everything else app-specific is plain FastMCP middleware added to the returned server. A second hook is a framework smell: stop and judge it.

**The API toggle.** Per app, in `blueprint.toml`: `[verbs] api = true|false`. The code calls `app.api(auth=...)` only when true. Blueprint checks: true ⇒ an auth guard is passed, an OpenAPI golden exists, cross-origin write test present. False ⇒ no `app.api` call. `auth` has no default (pass the path explicitly).

**What is cut from a2kay's marker layer, and why**
- `Hints` presets `READ_HINTS/ADDS/CHANGES` and the default `hints=CHANGES` on `write`: a silent default. Gone. A read verb has one valid combination (read-only, not destructive, idempotent), so `read` sets it; `write` demands the flags.
- `list_` and `VerbMarker.kind`: only `core/call_context.py` reads the kind (not verified beyond that file). Derive from `readOnlyHint`. Untested.
- `verb_derivation.derive_descriptors`/`VerbDescriptor`: ❌ cut, FastMCP's `tags`/`annotations`/`name` carry it. `derive_cli_verbs` and `derive_cli_aliases` move into `verbs` (the CLI tree).
- Internal job spoke (`build_internal_server`, names like `entity_read`): stays in a2kay. A second name for the same verb is a2kay's job SDK, not sameness. Cost: about 30 lines. Untested whether the spoke can use `include` with a name prefix; to check in the a2kay PR.

## 3. The two enforcement places

| place | catches | misses |
|---|---|---|
| typed decorator (pyrefly) | missing flag, contradicting flags, at edit time | a tool built another way |
| build check (`verbs.check`) | every registered tool without all four hints, whoever registered it; includes a raw `@mcp.tool` | a tool that exists only under a config flag not used in that build (`A2KAY_READ_ONLY`, `same_host`) |
| blueprint lint (`python -m verbs.lint`, AST) | raw `.tool(`, `add_tool(`, `FunctionTool.from_function(` outside `verbs`, on code the build never runs; repo with `fastmcp` dependency but no `verbs` | nothing about flag values |

Verdict on what the lint still adds (replaces `shelf-xu03` rules): **keep only the bypass ban** (it enforces "one way to declare", which the runtime check cannot see in unbuilt code; ruff TID251 cannot catch `server.tool` on an instance, shelf-xu03 facts). Rules 1, 2, 4 of xu03 are done by the decorator types and the build check. **Rule 5 (read-only tool that writes) refused for v1**: a denylist heuristic proves nothing and gives false comfort; the real route (`Reader`/`Writer` Protocols, xu03 row 5b) is untested and an a2kay refactor, not shelf work.

## 4. Blueprint rule
In `skills/blueprint/` profile for `fastmcp`: dependency on `verbs`; ruff TID251 entries; gate step `python -m verbs.lint`; `blueprint.toml [verbs] api` present; the `surface-integrity` row asking for annotation tests is rewritten (static rules replace those tests; the names-and-descriptions snapshot stays). `/blueprint` audit of any repo with FastMCP tools reports a missing piece and changes nothing until the owner says yes.

## 5. Migration order
| # | step | gate to start |
|---|---|---|
| 0 | moot: `mcp-http` 0.1.2 and `design.md` were already on shelf main when the build began (origin/main checked 2026-12-02) | done |
| 1 | `verbs` 0.1.0: decorators + check + server build (arg errors, error wire, schema trim, unknown tool) + API (mcp-http moved, renamed) + CLI via `verb-cli` + testing helpers; tag `verbs-v0.1.0` | 0 |
| 2 | blueprint rule + `verbs.lint` | 1 |
| 3 | a2kay PR: adopts `verbs`, deletes `_base.py` bulk, `verb_derivation.py`, generic `server.py`, generic CLI; separate a2kay PR | 1 |
| 4 | a2web PR: adopts `verbs`, deletes Typer `cli.py`, `error_wire.py`, hand-written annotations; parity golden shared by both apps | 1 (3 not required, but a2kay first shows the hooks are enough) |
| 5 | `verbs` 0.2.0: `mcp-feedback` folded in; a2web moves its import | 4 |
| 6 | remove (tags kept; done 2026-12-02): `argparse-mcp`, `mcp-result-wire`, `mcp-arg-errors`, `mcp-feedback`, `mcp-http`; close `shelf-xu03` as superseded (`bd dep add ... supersedes`) | 3, 4, 5 |
| 7 | phase 2 (not now, judge with evidence): lean-reply middleware, install/doctor commands (`mcp-clients`), through-server CLI | 4 |

Build rule: tests first. The first test is the two-app parity test (one fixture app, MCP/CLI/API surfaces agree on names, hints, flags, errors).

## 6. What a2kay deletes (estimate, nothing built; line counts of a2kay `origin/main`, bridge files only)

| file | now | after | basis |
|---|---|---|---|
| `routers/_base.py` | 155 | ~60 | guess: `Router`, audit slot and a2kay's own `read = partial(verbs.read, open_world=False)` stay |
| `verb_derivation.py` | 93 | 0 | guess: descriptors go, CLI helpers move |
| `mcp/server.py` generic part (`UnknownToolMiddleware`, `_argument_result` body, schema trim, build loop, `_listed`, spoke build) | 625 | ~420 | guess; ask notices, sync-stop, migration notice, sensitivity, `owner_api` stay |
| `cli/` generic part (`flags.py` forgive/decode, `render.py` exit codes, `verbs.py` tree, `verb_table.py`) | ~944 total | ~600 | guess; `fast.py` and `through_server.py` (server-side attach) stay |
| **a2kay total** | | **about −500 to −600** | guess, re-measure at PR time |
| a2web (second app) | `cli.py` 343, `error_wire.py` 120, hand-written annotations in `routers.py` | ~0 / ~0 / one decorator each | guess: about −450, plus it gains API opt-in with no new code |

What the count does not measure: sameness. The measure is the parity test passing on both apps with no per-app code beyond the verbs and the hooks above; lines can fall while behaviours still differ. The count also moves with where `shape` and the spoke land.

## 7. Open points for the owner (the plan assumes the recommended answer)
1. **Four hints, not three.** `open_world` is required too: MCP's default is `true`, the worst silent default. a2kay passes `False` everywhere. Recommended: four (matches `shelf-xu03` Q3).
2. **`verb-cli` stays its own package** (four plain shelf CLIs need it without `fastmcp`). You leaned merge.
3. **`mcp-result-wire` ditched, lean reply not promoted yet.** Promote a2kay's `LeanReplyMiddleware` only after a2web shows it needs the same (phase 2).
4. **`mcp-http` is not released on its own again**: `verbs` takes its code; a2kay's `import mcp_http` becomes `verbs` in the a2kay PR. Needs step 0 first.
5. **a2web as the second app** (it already uses FastMCP, `a2effect`, `lean-wire`). a2peer and a2db: no `fastmcp` in their `*.toml` (git grep found none), so no third candidate yet.

## 8. Corrections found while building (2026-12-02)
1. **`argparse-mcp` is not unused.** `use-cases/ogy--argparse-mcp.toml` (active; requester `ogy`) says ogy's `ogy-mcp` exposes every ogy subcommand as an MCP tool. The census grep missed it: ogy is not a repo under `~/Workspaces`, and the first shelf-side grep was cut at ten lines. Verdict changed to "keep until ogy retires its use-case", then superseded by the owner's no-deprecation rule (2026-12-02): `argparse-mcp` is removed; ogy stays pinned to its tag `argparse-mcp-v0.1.0` and gets no fixes. ogy's code was not read; whether it can move to `verbs` is unchecked.
2. **`mcp-result-wire` has an active a2kay use-case but no import.** `use-cases/a2kay--mcp-result-wire.toml` is active, while a2kay `origin/main` imports nothing from it (git grep). The use-case is stale; a2kay retires it in its adoption PR. Verdict unchanged.
3. **a2kay's census ran on a stale local branch first.** Re-run on `origin/main`: same import set, plus `mcp_http` (merged PR 162).
4. **Per-verb surfaces stay.** a2kay `origin/main` has about 40 verbs with `surfaces=` (`_CLI` operator verbs in `routers/admin.py`, `_SPOKE`, `_CLI_API`). They are stored as FastMCP tags `surface:mcp|cli|api` on the one registry; each surface lists the tools carrying its tag. No second list.
5. **No marker of our own.** Spike (fastmcp 3.4.4): `fastmcp.tools.tool` stamps a method, `server.add_tool(bound_method)` registers it, `typing.get_overloads` survives. `verbs.read/write` are typed wrappers over it; `VerbMarker`, `VERB_MARKER_ATTR` and `derive_descriptors` have no replacement to write. Hooks: two, named (`shape`, `hint_for`), not one.
6. **Constraints pinned by the first tests:** one registry (CLI, API and check read the built server's tool list; a raw `@server.tool` with full hints appears on all surfaces, one without fails); check runs at build and again at serve/mount; `import verbs` must not import fastmcp or starlette (a2kay's CLI fast path).
7. Bead dependency `shelf-siac` supersedes `shelf-xu03` was recorded; direction to confirm with `bd show`.

## 9. Built 2026-12-02 (slice C)
- `App.cli()` (`_cli.py`): `<group> <verb> --flags` over verb-cli's per-verb flags; `App.api(auth=, etag=, errors=)`: `auth` is a required ASGI wrapper. Both run `require_declared`.
- `python -m verbs.lint <dir>`: AST ban on raw `.tool`, `add_tool`, `from_function`.
- `_cli.py` imports argparse (one listed exception in `tests/test_arch_cli_surfaces.py`): VerbCli is one flat level. Move the nesting into verb-cli when a 2nd app needs groups; verb-cli must then release before `verbs-v0.1.0`.
- Not built: error wire, arg-error fold, schema trim, hooks, blueprint rule, a2kay/a2web adoption.

## 10. Built 2026-12-02 (slice D: error wire and argument errors)
- `App.server()` guards every tool with `ErrorWire` (typed error as itself, anything else a defect with a trace id) and adds `ArgumentErrorMiddleware`. A bad argument is `invalid_argument`; an unknown one is `unknown_argument` with the stale-tool-list hint. `App(hint_for=(tool, argument) -> str | None)` replaces that hint (a2kay's `_INSTEAD` table).
- The code moved from `mcp-arg-errors` into `verbs/_wire.py` and `verbs/_arg_errors.py`; `mcp-arg-errors` re-exported it for a while; it is removed (2026-12-02), a2kay moves to `verbs` directly.
- API surface unchanged: it is built without the guard, so a raised `AppError` answers its `http_status`.
- Not built: schema trim, a2kay's `shape` hook, blueprint rule, adoption PRs.

## 11. Built 2026-12-02 (slice E: schema trim, shape hook)
- `App.server()` advertises `lean(schema)` (`_schema.py`: no null or false default, no open `additionalProperties`, no null alternative, no nested `additionalProperties: false`). The API keeps the full schema. `App(shape=tool -> tool)` reshapes each MCP tool (a2kay's description edits).
- The API is Starlette over its own server of API-surface tools: MCP middleware (lean reply or TSV, notices) never applies to it, so HTTP replies are JSON. A notices endpoint is a later addition. Not yet pinned by a test.

## 12. Built 2026-12-02 (slice F: API is JSON, blueprint rule)
- A test pins that what an app adds to the MCP server (a reply-shaping middleware such as TSV) never reaches the API: HTTP replies are the plain JSON value. MCP tools and API tools carry no output schema (FastMCP would wrap a list as `{"result": ...}`).
- Blueprint: `framework.mcp.surface-integrity` now needs `verbs` in dependencies and a test that runs `verbs.lint`; the other `framework.mcp` rows are unchanged. TID251 entries and a lint gate step were not added: the lint runs as a test, so the existing pytest gate carries it.
- Measured cost (this machine, in-process, one GET): about 195 µs over a bare Starlette route; the spec, operations and routes are built once at `app.api()` (about 12 to 19 ms). Per request the cost is FastMCP's `call_tool` (tool lookup, argument validation, reply wrapping) plus the JSON the route writes. A direct-call fast path is possible and not built: no consumer has shown the 195 µs matters.

## 13. Built 2026-12-02 (slice G: CLI run, parity)
- `Cli.run(argv)` parses, calls and prints: the value on stdout as JSON (or the text), a failure on stderr; a typed error exits with its `cli_exit_code` (else 1), anything else is a defect with a trace id and exits 1.
- `test_parity.py`: one fixture app; the three surfaces list the same tools with equal hints, the CLI flags are the MCP arguments, one refusal has one code on MCP, API and CLI. This is the shelf's own parity test; the a2kay and a2web runs of it come with their adoption PRs.
- Left for later, not blocking the tag: the group nesting in `verb-cli` (then the argparse exception goes), `mcp-feedback` into `verbs` 0.2.0, the detection fix `shelf-siac.3` (the six waivers stay to 2027-01-15).

## 14. Probe corrections and 0.3.0 (2026-12-02)
Four probes (a2kay, a2web, API stack, ogy) read the real code; the gap designs are in `gaps.md`, the evidence in `probe-*.md`.
1. **a2web has no argument-error handling** of its own to delete: its `error_wire.py` covers the error wire only. The "−450 lines" for a2web in section 6 is a guess no probe confirmed; re-measure at its PR.
2. **a2web needs the a2effect migration first** (its errors are not `AppError`): an app-side prerequisite, filed in its adoption bead, not a `verbs` feature.
3. **Deletion counts** stay estimates until each adoption PR; the probes found concrete deletable code in all three apps, but `git diff --stat` of a pin swap is net-positive (a2kay: +10), so the count is not a success measure by itself. The measure is a second app writing no bridge code beyond verbs and hooks.
4. **ogy is a third consumer** (`yoselabs/ogy`), but its design decisions are not inputs (owner, 2026-12-02: vibe-coded; ogy is rewritten to the verbs shape). The generic gaps its probe found (sync verbs, `Reply`, `Only`, variadic positionals, shared flags) are closed in 0.3.0 because a2kay and a2web need them too.
5. **FastAPI refused** with a spike (empty reply schemas, 422 noise, 405 not problem+json, no overloads/ETag); Starlette stays.
6. Built: `verbs` 0.3.0 and `verb-cli` 0.5.0 (policy as parameters, open surfaces, API composition, lazy declaration, lenient flags). Not tagged or released until the owner says.
