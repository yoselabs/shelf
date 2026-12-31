# any-tasks

A live local beads task board and bounded detached task sync. Requires `bd` on PATH; POSIX only.

Default view: the board presents the task backlog as a live local page; sync stores its complete attempt and failure status as JSON.
Opt-ins: `board --prefer` chooses the first port to try; `sync --status` reports pending or failed syncs; timeout and backoff bound attempts.

```sh
any-tasks board
any-tasks board --prefer 21500
any-tasks sync
any-tasks sync --status
```

The board binds `127.0.0.1` at a stable preferred port per worktree, walking past occupied ports. It writes its PID and URL
under `.cache/tasks-board.*`, polls beads with a two-second cache, and serves the bundled CSS and JavaScript.

Sync returns immediately and runs up to three bounded attempts in a detached worker. Fresh successful syncs skip unchanged
databases; concurrent requests share a worker for the resolved database. `--timeout` defaults to 90 seconds (maximum 300),
and `--backoff` defaults to 2 seconds (maximum 5). `--status` reports pending or failed syncs. Status aliases and runtime
files retain blueprint's names so the extracted program reaches the same state.

Extracted from blueprint on 2026-12-31. Candidate, version 0.1.0; blueprint keeps its own implementations in this step.
