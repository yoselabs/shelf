# any-sandbox — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(see the ledger for why). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

- 0.2.0: `Box(..., network='off')` new field, `Network = Literal['off', 'on']`, any other value → ValueError; `'on'` → `profile` drops the network deny rule; `'off'` (default) → unchanged. `Network` exported.
- 0.1.0: new. `Box(writable, hidden=(), frozen=(), temp=True, reopened=())` (absolute paths, else ValueError); `credential_paths(home) -> tuple[Path, ...]`, `CREDENTIALS`; `profile(box) -> str` (sandbox-exec SBPL, pure); `check(*, platform='', runner) -> str | None` (reason or None, runs a real probe, no cache); `require(...)` raises `UnenforceableError(reason)`; `wrap(box, command) -> argv`; `child_env(box, parent_env)` = `child_env.build_env`; `run(box, command, *, parent_env, cwd=None, timeout=None) -> CompletedProcess`. macOS only; any other platform → `UnenforceableError`, nothing runs. Extracted from any-agent `harnesses/opencode_sandbox.py`.
