# MCP server conventions

Framework layer on [python.md](python.md) (every Python rule applies) for a Python MCP server on the standalone `fastmcp`
package. `{{mcp_root}}` = the folder holding the `pyproject.toml` that declares `fastmcp`.

## Tools per role

| role | tool | enforced by |
|---|---|---|
| framework-version | `fastmcp` in `[project].dependencies` with a lower bound and a major cap, locked in `uv.lock`; one test asserts the negotiated protocol version | config check, test |
| project-hygiene | no `print()` in server code (ruff `T20`); logs → stderr; stdout carries only JSON-RPC | ruff, stdio test |
| build | stdio smoke test: real subprocess, handshake, list tools, one call, one bad call | gate (`pytest`) |
| tests | in-memory `Client(server)` contract tests; Gherkin through `mcp-steps` where steps are shared | gate (`pytest`) |
| surface-integrity | every tool declared with `verbs.read` or `verbs.write` (four hints required), `verbs.lint` run as a test (no raw `.tool(`); tool list = committed snapshot; property tests over the live list (description, annotations, schema) | gate (`pytest`) |
| architecture | the core does not import `fastmcp`; the server module is a thin adapter | untested (python-uv architecture tool open) |
| binary-assets, embedded-script-lint, ci, hooks | not applicable | - |

## Run

```bash
just check                          # includes the contract and stdio tests
uv run pytest tests/contracts -q    # the tool-list snapshot and property tests
uv run fastmcp inspect <file.py>:mcp --format mcp   # what a client would see, as JSON
```

## Rules

- Never write to stdout from server code; log to stderr. One stray stdout line breaks a stdio session.
- Every tool sets all four annotations: `readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint` (FastMCP's
  defaults are pessimistic: not read-only, destructive, open-world).
- Read tool → `readOnlyHint=True`, `destructiveHint=False`. Deletes or overwrites → `destructiveHint=True` (clients ask the
  human first).
- Description is for a model: what it does, when to use it, each argument, what comes back, what it does not do.
- Argument names say what the value is (`user_id`, not `user`); closed set → enum, not a free string.
- Inputs typed (pydantic model or annotated parameters); never hand-write `inputSchema`.
- Return a model, dataclass or dict (→ `outputSchema` + `structuredContent` generated); keep text content short.
- Failure → a result with `is_error=True` and an actionable message (what was wrong, what a valid call looks like). Never a
  traceback, never a masked "Error calling tool".
- Bound every list: a default limit, a cursor or range, a note in the result when truncated.
- Tool names: stable, snake_case, 1-128 chars of `[A-Za-z0-9_.-]`. A description never names a tool that does not exist.
- Description or schema change → on purpose: run the snapshot update, read the diff, commit both. The snapshot is the public
  contract.
- Secrets (tokens, keys) from the environment or a secret store; never in tool arguments or output (both enter the model's
  context).
- HTTP server: validate `Origin`, bind `127.0.0.1` unless told otherwise, require auth on every non-local connection (spec;
  DNS rebinding reaches local servers).

## Layout

| thing | where |
|---|---|
| Server object, tool registration, error mapping, annotations | one module (`<pkg>/mcp/server.py`): an adapter, no domain rules |
| Domain logic | the core package, importable and testable without `fastmcp` |
| Contract tests, snapshot | `tests/contracts/` (`test_tool_list.py`, `<name>.snapshot.json`) |
| Stdio smoke test | `tests/test_stdio_serves.py` |

## Traps

- FastMCP 4 dumps `ToolAnnotations` in snake_case without `by_alias=True` (3 does not care). Dump the snapshot with
  `model_dump(mode="json", by_alias=True, exclude_none=True)` to match the wire. A 3 → 4 bump adds `title` to every tool in
  the snapshot.
- `strict_input_validation` is off by default (`"10"` → `10`). Decide on purpose; the wrong-type contract test matches the
  choice.
- `mcp.server.fastmcp` is removed in `mcp` 2.x (`MCPServer` instead). Depend on `fastmcp`, not the SDK's server class;
  import `mcp.types` only for a content type.
- FastMCP masks a tool body exception before middleware sees it → convert at the tool boundary (`ToolError`, or `verbs`,
  which guards every tool), else the model gets a generic message.
- Sync tools run in a thread pool (FastMCP ≥ 3); don't rely on the event loop.
- A banner or `rich` console on stdout breaks stdio; FastMCP's goes to stderr, yours must too.
- Tool list order deterministic (newer protocol revisions: SHOULD): register in a fixed order, sort in the snapshot.
- `fastmcp` and `mcp` majors move together (FastMCP 4 ↔ `mcp` 2.x; 3 ↔ 1.x). Never pin them apart.
