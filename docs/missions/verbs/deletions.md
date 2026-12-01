# a2kay deletions when it adopts mcp-http and a2effect `http_status`

Status: draft (bead shelf-lb7t.11). The measure ticket .7 (a2kay adopts) is accepted against.

## How measured
- Before: `wc -l` on a2kay at `/Users/iorlas/Workspaces/a2kay`, 2026-12-01. Source files from `main` (`5072f240`) and the experiment worktree `claude/silly-poitras-d5fb53` (`05e365e3`) agree to the line.
- `backend/tools/openapi/` exists **only on the unmerged experiment branch** `05e365e3` (beads a2kay-m41t, a2kay-rer8). On `main` the HTTP surface is the owner API alone. Both baselines are totalled below.
- After: an estimate, with the reason. **sure** = the code goes because mcp-http or a2effect does the same job, read in the source. **guess** = depends on a design choice or an unverified check (.9), or is a size estimate of what stays.
- Counts are lines of a2kay (`wc -l`, blanks and docstrings included). The ~400 lines of `mcp-http` in the shelf are not counted: the owner's measure is a2kay's own code.
- a2kay is read-only for this note; nothing there was edited.

## Table A: the experiment's OpenAPI tooling (branch `05e365e3`, not on main)
| file | before | after | basis | what replaces it |
|---|---|---|---|---|
| `backend/tools/openapi/adapter.py` | 92 | 12 | guess | `mcp_http.mount(server)` over a built FastMCP server. Goes: the Starlette routes, `run`, `_problem`, `status_of`, `KIND_STATUS`, `CODE_STATUS` (a2effect `http_status`), and the 5 private imports of `a2kay.mcp.server` (`_WIRE`, `LeanReplyMiddleware`, `_a2kay_version`, `_argument_result`, `_descriptors_for`): the server is built by a public factory instead. Stays: that factory call and the ETag revision callback (a2kay-gail). |
| `backend/tools/openapi/emit.py` | 138 | 15 | guess | mcp-http emits OpenAPI 3.1 from `tool.parameters`, `tool.annotations` and `typing.get_overloads` (one operation per overload). Stays: `_lean` (the contract's lean pass, 9 lines) and `_wire_name`, a2kay's wire aliases. Whether a hook for them is needed is a design question. |
| `backend/tools/openapi/mutate.py` | 106 | 40 | guess | The design's test list has a "mutation test fails tsc" in mcp-http. Stays: the call into a2kay's own frontend `tsc`, which only a2kay can run. |
| `backend/tools/openapi/run.py` | 27 | 10 | guess | Golden-snapshot driver (design: per-app golden snapshots ship in the first release). |
| `backend/tests/tools/openapi/test_openapi.py` | 140 | 40 | guess | The golden snapshot and the parametrized checks move into mcp-http; a2kay keeps its own golden. |
| **Subtotal A** | **503** | **117** | | **-386** |

## Table B: on `main` today
| file | before | after | basis | what replaces it |
|---|---|---|---|---|
| `backend/src/a2kay/transport/owner_api.py` | 118 | 20 | sure that the ASGI plumbing goes (`OwnerApi`, `_body`, `_object`, `_reply`, `MAX_BODY`, the 404/405 handling); guess on the 20 | mcp-http GET/POST routes. Stays: `_normal_visibility` (drops `sensitive`, ADR 0077/a2kay-qh19) and the wiring. Behaviour changes: reads become `GET`, errors become `application/problem+json` (a2kay's UI must move with it: ticket .7). |
| `backend/src/a2kay/mcp/server.py` `owner_api()` and `_listed` (lines 541-581) | 41 | 10 | guess | The read-only filter (`d.hints.read_only`) becomes `readOnlyHint` selection by mcp-http. If mcp-http offers no "mount reads only" option, this stays larger. The other 559 lines of the file stay: middlewares, schema cleanup and the CLI endpoint are a2kay's, not HTTP. |
| `backend/tests/transport/test_owner_api.py` | 85 | 30 | guess | Route behaviour is tested in mcp-http; a2kay keeps the `sensitive` drop and the default-deny auth check. |
| `backend/src/a2kay/verb_derivation.py` | 93 | 35 | guess | `VerbDescriptor` and `derive_descriptors` (about 58 lines) read a marker off the function. FastMCP tool `tags` (surfaces), `annotations` (hints) and `name` (mcp_name) can carry all of it. Stays: `derive_cli_verbs` and `derive_cli_aliases`, which are CLI. Depends on whether verbs registered as bound methods work as FastMCP tools (unverified, .9). |
| `backend/src/a2kay/routers/_base.py` | 155 | 70 | guess | `Hints`, `READ_HINTS`/`ADDS`/`CHANGES`, `VerbMarker`, `_expose`, `_stamp`, `read`/`write`/`list_` (about 100 lines) shrink to thin decorators that fill FastMCP annotations and tags. Stays: `Router`, the `Surface` literal and the audit slot. `core/call_context.py` reads `VERB_MARKER_ATTR` for a verb's kind; not measured, may keep a smaller stamp alive. |
| `backend/tests/test_verb_derivation.py` | 141 | 70 | guess | Follows `verb_derivation.py`. |
| `backend/src/a2kay/core/typed_errors.py` | 566 | 568 | sure | Adds `http_status = 404` to `not_found` and `409` to `version_conflict`. Costs 2 lines. The kind table is already in a2effect (`errors.py`: 400/401/403/503). |
| **Subtotal B** | **633** | **237** | | **-396** |

## Net
| baseline | before | after | net |
|---|---|---|---|
| **main only**: Table B before; after = B after + the adapter-equivalent a2kay still writes (A after, because adoption creates it if the experiment is never merged) | 633 | 354 | **-279** |
| **experiment merged first**: A + B | 1136 | 354 | **-782** |

The honest number for ticket .7 is **-279** unless the experiment branch lands on `main` before adoption; then it is -782. Judge .7 against the baseline `main` has on the day it starts. Of the 1136, only the lines marked **sure** (the `owner_api.py` plumbing, the status tables, the 5 private imports, the 2-line cost) are firm; the rest are size estimates and should be re-measured when .7 closes.

## Checked and not deleted (0 lines)
| area | lines | why mcp-http and `http_status` do not cover it |
|---|---|---|
| `backend/src/a2kay/cli/` (6 files) | 944 | Already on shelf `verb-cli` and `mcp-bridge`. mcp-http has no CLI. FastMCP generate-cli versus verb-cli is the open check in .9; no deletion counted. |
| `backend/src/a2kay/owner/bridge.py` | 152 | The stdio bridge to the shared server, an MCP client matter, not HTTP. |
| `backend/src/a2kay/mcp/server.py` middlewares and schema cleanup | about 450 | Render, lean reply, asks, migration notice, sensitivity: a2kay behaviour that every surface keeps. |
| `backend/src/a2kay/transport/` others (browser guard, healthz, endpoint, UI static, version) | about 1200 | Not verb projection. `BrowserGuard` stays in front of the mcp-http routes (default-deny auth test in the design). |
| `backend/tools/contract/contract.py` and `contract/schema.json` | 248 | The experiment's verdict keeps the contract. |

## What could move the number
- **Largest unknown:** whether a2kay can keep `Router` and `@read/@write` as thin wrappers or must register verbs as native FastMCP tools. Table B rows `_base.py` and `verb_derivation.py` (248 lines before) depend on it; they swing by about 100 lines either way.
- mcp-http offering no read-only mount filter or no hook for a2kay's wire aliases keeps about 30 more lines in a2kay.
- Not counted: the UI move from POST `/api/<verb>` to GET plus ETag (`frontend/rpc.js` 37 lines and its tests), which ticket .7 also touches.
