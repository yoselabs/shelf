# any-dev

**Stop letting a dev server's port be a number another process can take.** A stable preferred port per worktree and role; a
listening socket bound on `127.0.0.1` and held for the whole session; a child started with that descriptor inherited, so
restarting the child never frees the port. The kernel refuses the other claimants; no registry has to be consulted. POSIX only.
Born `candidate`; slices B1 (ports and handoff), B2 (the session: spec, `up`/`stop`/`restart`/`status`) and B4 (the index of the
user's sessions, `status --all`, `open`, `logs`, `restart_on`, the `any-dev` console script) are here
(`docs/missions/blueprint-next/evidence/dev-experience.md`).

Default view: three functions, no state: `preferred_port` returns a number, `hold` returns a bound listening socket, `spawn_with_socket` returns a `Popen`.
Opt-ins: `hold(walk=)` bounds the walk (default 64 numbers); `spawn_with_socket(cwd=, env=, stdout=, stderr=)`.

```python
import sys
from any_dev import hold, preferred_port, spawn_with_socket

sock = hold(preferred_port(repo_root, worktree, "api"))   # the number to ask first; the kernel's answer is the truth
url = f"http://127.0.0.1:{sock.getsockname()[1]}"         # always the literal 127.0.0.1, never localhost
child = spawn_with_socket([sys.executable, "-m", "uvicorn", "app:app", "--fd", "{fd}"], sock)
# restart: stop_tree(child), spawn_with_socket(...) again with the same `sock`; the port was never released
```

## Contract

| rule | behaviour |
|---|---|
| Stable number | `preferred_port` is pure and the same in every process (sha256, never the per-process `hash()`): `21000 + int(first 64 bits) % 8000` over repo, worktree and role joined by NUL. 21000-28999 is under the ephemeral ranges (macOS 49152, Linux 32768), so a port-0 bind or an outbound connection of another program never lands in it. A NUL in a part is refused. Two worktrees can hash alike (1 in 8000): the second walks on. |
| The hold | `hold(preferred)` binds `127.0.0.1` through `async_scope.asgi.bind_loopback` (SO_REUSEADDR, listening) and returns it. The caller keeps it open and closes it to release. A number is skipped when a connection to it is accepted or does not answer with a refusal (a wildcard `0.0.0.0` listener included), or when the bind says `EADDRINUSE`; `NoPortError` after `walk` numbers. |
| Non-inheritable | The socket is non-inheritable until `spawn_with_socket` hands it to one child by `pass_fds`; it stays non-inheritable here. |
| Handoff | `spawn_with_socket` needs `{fd}` in argv (replaced by the descriptor number, the same number in the child) and passes only that descriptor. The child is a session leader, so `stream_proc.stop_tree` stops its tree. |
| Address, not port | The hold is per address. Every url is the literal `127.0.0.1`; `localhost` tries `::1` first on macOS and can reach another process. |

## What was measured (macOS 27.2, Python 3.12, uvicorn 0.51.0, pnpm 10.32.1, node 24.14.0)

Each row is a test in `python/tests/`; a red one changes the design (`dev-experience.md`, section 6(a), scenarios 1-6).

| # | scenario | result |
|---|---|---|
| 1 | a foreign bind on the held `127.0.0.1:P` with plain, `SO_REUSEADDR` or `SO_REUSEPORT` | green: all three refused with `EADDRINUSE` |
| 2 | a foreign `0.0.0.0:P` listener (`SO_REUSEADDR`) beside the hold; a client of `127.0.0.1:P` | green: the wildcard bind succeeds, and the holder's service answers (also via `localhost`). The other order (wildcard first): the kernel lets a `SO_REUSEADDR` bind sit beside it and would take its loopback clients, so `hold` walks past a number something listens on |
| 3 | the `[::1]:P` guard (bound, not listening) | **red, guard dropped.** It refuses foreign `::1` binds, but a `::1` client is not refused: its connect stalls to its whole timeout (7.8 s of 8 s, against 0.02 s with no guard). `[::]:P` with `SO_REUSEADDR` still binds beside it. The first rule stays: every url spells `127.0.0.1`. Without the guard a foreign `[::1]:P` bind succeeds |
| 4 | the preferred number taken by a foreign process | green: the next number is bound (`> taken`, within the walk) |
| 5 | `uvicorn --fd N` handed a TCP listening socket (`config.py` labels it `AF_UNIX`) | green: the request is answered; the label is cosmetic |
| 6a | stdlib `http.server` through `uv run` | green |
| 6b | the same through a Python wrapper that re-passes the descriptor with `pass_fds` | green |
| 6c | the same through `pnpm exec` | **red.** `pnpm exec` starts its command with descriptors 0-2 only; a server given `--fd` gets `EBADF`. Cause: node marks the descriptors it starts with close-on-exec, up to 16 and on to the first gap, so its `spawn` drops them (a bare `node` relay shows the same; a socket numbered 17 or higher behind a gap survives, so it is not to be relied on). A service behind pnpm gets a port (`listen = "port"`), not a socket; the design must say so. Skipped only when pnpm or node is not on PATH. pnpm 12.21.0 on Linux does pass the descriptor on; the refusal stays, since the loader does not read the pnpm version |

## The session (B2)

`python -m any_dev up|stop|restart|status [--root WORKTREE]`, exit 0 or 1. The same as the console script `any-dev` (install once as a uv tool). The spec is `<worktree>/.config/dev.toml`:

```toml
[[service]]                       # in start order of `needs`; name and command are required, and ready unless it is a worker (below)
name = "api"
cwd = "backend"                   # inside the worktree; default "."
command = ["uv", "run", "--frozen", "uvicorn", "app.main:app", "--fd", "{fd}"]   # {fd}: an inherited socket; {port}: a number
ready = "/healthz"                # GET on 127.0.0.1 below 400 = ready
start_timeout = 30                # seconds of silence before the start is a failure (default 30)
env_pass = ["API_*"]              # names or PREFIX* of the caller's environment that reach the service (child-env rules)
restart_on = ["backend/src/**/*.py"]   # globs of the worktree; a saved match restarts this service alone (see below)

[[service]]
name = "jobs"                     # a worker: no {fd}, no {port}, no ready; started, supervised and restarted like the rest
command = ["uv", "run", "--frozen", "python", "-m", "app.worker"]
restart_on = ["backend/src/**/*.py"]

[[service]]
name = "web"
command = ["pnpm", "exec", "vite", "--host", "127.0.0.1", "--port", "{port}", "--strictPort"]
ready = "/"
needs = ["api"]                   # started after api is ready, given DEV_API_URL
primary = true                    # marked "<- open this"

[session]
before = ["python3", "backend/tools/dev_seed.py"]   # one command, run to its end before any service starts
max_rss_mb = 4096                                   # the services' whole trees; a breach stops the session and `status` names it
```

Every service also gets `DEV_SESSION`, and `PORT` (its own number) unless it is a worker. Files live in `<worktree>/.cache/dev/`: `session.lock` (the
supervisor's `process-lock`, so the kernel says whether it lives), `session.json` (the record, rewritten atomically), `logs/<service>.log`
(rotated per start), `supervisor.log`, `requests/` (a `restart` asks through a file), `touched` (the idle clock).

| rule | behaviour |
|---|---|
| Worker | A command with neither `{fd}` nor `{port}` is a worker (a queue consumer, a scheduler): no socket, no url, no `PORT`. It is started in `needs` order, supervised (up while its process runs; one that dies is respawned or fails the session like any service), restarted by `restart S` and by `restart_on`, stopped by `stop`, its log read by `logs S`. `status` and `status --all` show `no port` where the url would be (`--all --json`: `url` null, `listens` false); `open S` says `no port`. It has no `ready` (refused: nothing to probe), cannot be `primary`, and nothing can `needs` it (no `DEV_<NAME>_URL` to give) |
| Refusals | The loader refuses, before anything starts: both `{fd}` and `{port}` in one command, a `ready` with neither, no `ready` with one of them, `0.0.0.0` anywhere in a command, a bare `--host` or one whose value is not `127.0.0.1`, `host: true`, the word `localhost` in a command, `ready` that is not a path, `{fd}` behind `pnpm` or `npx` (6c: `pnpm exec` drops descriptors above 2; use `{port}`; npm, yarn and a bare node server are unmeasured, not refused), unknown keys, duplicate or colliding names, unknown or cyclic `needs`, `cwd` outside the worktree |
| `up` | One detached supervisor per worktree holds every `fd` socket and starts the services in `needs` order, each waiting for its ready path. A live session is only reported (nothing started, the idle clock restarts). A failure stops everything and prints the last 15 log lines of the service that failed (exit 1) |
| `restart S` | The supervisor stops and starts S; its socket stays held, so the port cannot be taken meanwhile and the url does not change. A `port` service re-reserves its number (it moves, and the record says so, only if something took it) |
| `stop` | SIGTERM to the supervisor named by (pid, start token); services stop last-started first, trees included. Leftovers of a dead supervisor are stopped by recorded pid and start token, never by name; a recorded pid that is another process now is not signalled |
| Orphans | A watcher process holds the read end of a pipe whose write end the supervisor keeps; on the supervisor's death (SIGKILL included) the kernel closes it and the watcher stops every registered child that still has its recorded start token |
| Idle | `max_idle` (`up --max-idle SECONDS`, 0 never; default 2 h when `up` has no terminal on stdin, never from a terminal, recorded in `session.json`): a session nobody asks about stops itself, `status` says `idle`. `status`, `up` on a live session and `restart` restart the clock (a later `open` will too). Stopping a session when its worktree is removed is not done here: bead needed |

### What was measured (macOS 27.2, real supervisor and children)

| # | scenario | result |
|---|---|---|
| 7 | `restart api` while a foreign process binds the api port in a loop | green: no foreign bind succeeded in 20+ tries, the url is unchanged, the api pid changed |
| 8 | two worktrees of one real git repo, both `up` | green: four distinct urls, each web's `DEV_API_URL` is its own api's |
| 9 | `up` on a live session | green: 0.13 s in a fresh process, supervisor and service pids unchanged |
| 10 | SIGKILL of the supervisor, three services, two of them ignoring SIGTERM | green: all gone within 2 s (0.04 s with polite services), lock free |
| 11 | a recorded pid with another start token | green: `stop` and `up` leave it alone; a pid with the matching token is stopped |
| 12 | a service that never answers | green: exit 1 after `start_timeout`, its log lines printed, nothing alive, lock free |
| 13 | refused commands | green: `python/tests/test_dev_spec.py`, one row per refusal |
| 14 | tree over `max_rss_mb` | green: the session stops at the next one-second poll, `status` prints the breach |

## The index, `status --all`, `open`, `logs`, `restart_on` (B4)

Every verb exits 0 when it did what was asked and 1 when not (a refusal, no session, an unknown service); a bad flag is 2.
`status` in a worktree still exits 1 unless every service is ready; `status --all` is a listing and exits 0.

| verb | does | prints |
|---|---|---|
| `status --all [--json]` | every live session of this user, from any folder | one row per service: `SESSION` (`<repo>@<worktree folder>`), `SERVICE`, `STATE` (`up`, `down`, `starting`), `URL` (literal `127.0.0.1`), `PID`, `AGE`, `WORKTREE`; `no sessions` when none. `--json`: a list of objects with the keys `session`, `repo`, `worktree`, `service`, `state`, `url`, `pid`, `age_s`, `primary` |
| `status --json` | this worktree | the same rows of this session |
| `open [service] [--root W] [--session NAME] [--open]` | the primary service (or the only one, or `service`) | its url; also opens it with the platform opener (`$BROWSER` first) when stdout is a terminal or `--open` is given. Counts as use (idle clock) |
| `logs [service] [--tail N] [--root W] [--session NAME]` | the last N lines (default 50) of that service's log file, no follow | the lines; exit 1 for an unknown service or no log yet |

Which session `open` and `logs` mean: `--session` (a prefix of `<repo>@<folder>`) among all the user's live sessions; else `--root`; else the
worktree the current folder is in (it has `.config/dev.toml` or `.cache/dev/`); else, from outside any worktree, the only live session. Several
of them are refused (exit 1) with the list, never guessed. `any-dev open` in a worktree with no live session says so and exits 1.

| rule | behaviour |
|---|---|
| Index | One pointer file per session, `<state>/any-dev/sessions/<digest of the worktree path>.json` (worktree, supervisor pid, supervisor start token), where `<state>` is `app-dirs` `state_dir`: `$XDG_STATE_HOME`, else `~/.local/state`. `up` writes it (again on every `up`, so a session started before the index is picked up and a deleted pointer comes back) |
| Prune on read | A pointer whose supervisor is gone or is another process now (pid plus start token), whose worktree folder is gone, or that does not parse, is deleted; the entry is absent. The rows come from each session's own `session.json` with a live readiness probe (the index holds no state) |
| Unwritable index | `up` still succeeds and prints `index unavailable (<path>): ...` once on stderr; `status --all` prints the same once when it cannot list or clean the index, and still prints every row it could read. The worktree's own `status` is unaffected |
| `restart_on` | A list of globs of the worktree on a service (`**` recursive; no `..`, no absolute path). The supervisor polls their size and mtime (`stat`, no file opened, no dependency) every 0.4 s and restarts that service alone after the change held still for one poll; its socket stays held, so the url does not change and no other service is touched. A start, restart or respawn takes the files as they are, so a save is acted on once. No page reload after a restart yet |

### What was measured (macOS 27.2, real supervisors and children)

| # | scenario | result |
|---|---|---|
| 15 | a supervisor killed with SIGKILL, then `status --all` | green: its entry is absent and its pointer file is gone; the live session's pointer stays |
| 15b | a pointer whose pid is alive but with another start token, one whose worktree is gone, one that is not JSON | green: all deleted, none listed |
| 16 | `restart_on` of api matches a saved file, web has its own `restart_on` | green: the api pid changes, its url, the web pid and the supervisor are unchanged, and the new api answers on the same url |
| 17 | two temp worktrees, `status --all --json` from another folder | green: four rows, each with its own url and pid, the stable keys |
| 18 | `open` from outside a worktree with two sessions | green: exit 1, stdout empty, both names listed |
| 19 | index folder where a file is (cannot be created), and a read-only index holding a dead pointer | green: `up` exits 0 and says `index unavailable` once; `status --all` says it once and keeps the readable rows |
