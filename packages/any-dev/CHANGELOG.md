# any-dev — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(see the ledger for why). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

- 0.1.0: new `preferred_port(repo, worktree, role) -> int` (`BASE=21000` + first 64 bits of sha256 over the NUL-joined parts, mod `SPAN=8000`; a NUL in a part ⇒ ValueError; pinned golden `("/work/repo","/work/repo/wt","web") -> 28500`)
- 0.1.0: new `hold(preferred, *, walk=WALK) -> socket.socket` (listening, 127.0.0.1, non-inheritable; skips a number something accepts on or that says EADDRINUSE; `NoPortError` after `walk=64` numbers; ValueError on a number outside 1..65535 or `walk < 1`); no `::1` guard (measured to stall `::1` clients)
- 0.1.0: new `spawn_with_socket(argv, sock, *, cwd, env, stdout, stderr) -> Popen[bytes]` (`{fd}` in argv required, only `sock` inherited via `pass_fds`, child a session leader, a signal during the spawn stops it)
- 0.1.0: new dependencies `async-scope>=0.5,<1`, `content-digest>=0.2,<1`, `stream-proc>=0.21,<1`
- 0.2.0: new `load_spec(path) -> Spec` for `.config/dev.toml` (`[[service]]` name, cwd, command with one of `{fd}`/`{port}`, ready, needs, primary, start_timeout, env_pass; `[session]` before, max_rss_mb); refuses `0.0.0.0`, bare or non-`127.0.0.1` `--host`, `host: true`, `localhost`, `{fd}` behind pnpm/npx, unknown keys, cycles ⇒ `SpecError`
- 0.2.0: new `up(root, env, *, max_idle=7200.0) -> Status` (the CLI passes 0 when stdin is a terminal), `stop(root) -> bool`, `restart(root, service)`, `status(root) -> Status`; `SessionError`; files under `<root>/.cache/dev/`; `python -m any_dev up|stop|restart|status [--root]` exit 0|1
- 0.2.0: `NoPortError` now also derives from new root `DevError` (still a `RuntimeError`); `SpecError(DevError, ValueError)`, `SessionError(DevError)`
- 0.2.0: new dependencies `any-proc>=0.7,<1`, `atomic-io>=0.5,<1`, `child-env>=0.5,<1`, `process-lock>=0.7,<1`
