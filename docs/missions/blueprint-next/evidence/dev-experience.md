# Dev experience: one command runs a worktree's backend and frontend with hot reload, on ports no other worktree can take

Written 2026-12-20. Research and design only: no code changed, no bead filed, nothing installed, nothing run except read-only probes.
Owner request (2026-12-20, intent): most repos are a Python backend plus a Vite frontend; he wants both hot-reloaded, a preview he can open
at any moment, no port collisions across many worktrees, the frontend wired to its own backend only, safe restarts, a view of what runs
where, and one small-output command for agents.

## 0. Sources, method, rules

- Read at main `e6fe7791`: `packages/{any-supervise,any-proc,stream-proc,process-lock,any-lease,any-local-service,async-scope,app-dirs}`,
  `packages/blueprint/src/blueprint/{just/tasks.just,tasks_board/board.py,profiles/frameworks/vite.toml,module_decl.py}`, ADR 0006, 0007, 0015.
- Read-only reference clone of fda-docs-agent, `proof5-a` (FDA): `justfile`, `backend/tools/dev.py` (393 lines), `frontend/dev/dev-server.mjs`,
  `frontend/dev/shell-plugin.mjs`, `backend/src/sdschanges/serve/cli.py`, `docs/decisions.md` (2026-12-18 dev-mode entry), `.config/blueprint.toml`.
- Read-only: `~/Workspaces/ogy` (`ui/vite.config.ts`, `src/ogy/web/serve.py`, `justfile`).
- Installed sources, not memory: vite 7.3.8 (`proof5-a/frontend/node_modules/vite/dist/node/chunks/config.js`), uvicorn in ogy's venv
  (`main.py`, `config.py`, `supervisors/basereload.py`).
- Probes run here: `lsof` listeners, `sysctl net.inet.ip.portrange.*`, `getaddrinfo("foo.localhost")`, and a bind matrix against a held
  `127.0.0.1:P` listener (section 2).
- The reference tools in section 5 are judged **from memory, nothing installed, nothing fetched**: each verdict is marked untested where it rests on that.
- Cost: S <= 1 day, M 2-4 days, L > 4 days, estimates from reading. Cut-off (roadmap.md): after the `.5` proof only defects qualify; this is a
  **feature** the owner asked for by name, so it is taken as his exception to the cut-off. B0 below is a **defect** and needs none.

## 1. What the evidence says, against the request

| the request assumes | what is on disk | consequence |
|---|---|---|
| the stack is FastAPI + Vite | FDA's backend is stdlib `http.server` (`serve/cli.py:109`); FastAPI was refused in writing (`docs/decisions.md` 2026-12-18: about ten locked packages, `pydantic` forbidden by the import contract). ogy is Starlette + uvicorn serving a **built** bundle, with no dev server and no `dev` recipe at all. FastAPI + Vite exists only in non-priority repos (`emsteel/hse-rag` + `chat-frontend`, `full-stack-fastapi-template`) | the design is **server-agnostic**: a service is an entry command that accepts a listening socket or a port. A uvicorn-only design fits neither priority repo |
| nothing exists yet | FDA already has `just dev` (`backend/tools/dev.py`), written 2026-12-18: free ports, Vite HMR, a proxy, a per-worktree record `.dev/dev.json`, `--no-open` for agents | `dev.py` is the **donor** (ADR 0006: extracted, never invented). About 150 of its 393 lines are generic and are the package; the rest (seeding, prepare, render) is FDA's and stays |
| the port is the problem | the donor already has the three bugs the owner fears, see below | the fix is a mechanism, not a number scheme |
| ports are only a dev-server matter | blueprint itself renders a fixed port: `tasks port="3100"` (`just/tasks.just:6`, `board.py:27`), and task-loop's dashboard also serves 127.0.0.1:3100 (a listener on 3100 was up at read time) | two worktrees running `just tasks` collide, and the board collides with `tl dash`. The standard breaks the row it is about to add: **defect**, bead B0 |

The donor's bugs, by line (`backend/tools/dev.py`):

- `free_port()` (l.109-112): binds port 0, **closes**, returns the number. Between the close and the child's bind any process may take it.
  `serve.py` then walks on from that number (`serve/cli.py:97-105`, up to 20 ports, skipping a port whose `/ping` names another page) and
  binds elsewhere, while `dev.py` waits for `/ping` 200 on the **first** number (`wait()`, l.274-283) and gives it to Vite. If the taker is
  not an FDA server the start fails after 30 s. If the taker is **another FDA worktree's server**, `/ping` answers 200, `wait()` does not
  compare the page, and Vite proxies this worktree's page to the other worktree's backend: a decision saved here lands in the other
  worktree's `decisions.json`. That is request point (3), "another version of the same project", reachable today.
- `restart_server()` (l.249-252): stops the server, starts it again on the same number. Request point (4), exactly, with the same outcome as above.
- `stale_cleanup()` (l.144-156): kills a recorded pid when `ps` shows `serve.py` or `vite` in its command. A recycled pid that is another
  worktree's Vite is killed. `any-supervise` exists because killing by pattern once killed another session's processes (its catalog note).
- No list across worktrees: the record is `.dev/dev.json` in one worktree. Request point (5) is unanswered.
- Foreground only: an agent's tool call ends at 120 s; `--no-open` does not detach. Request point (6) is half answered.

One thing the donor gets right and the request does not mention: `ours(port, page)` (`serve/cli.py:60`) asks `/ping` **who** is on the port.
Cross-connection is an identity question. A port number only stands in for identity while something holds it.

## 2. The mechanism: the session holds the sockets

Three families exist. Only one survives a process that does not take part.

| strategy | who enforces it | stops a foreign process | verdict |
|---|---|---|---|
| random free port (bind 0, close, pass the number) | nobody | no | ❌ the donor's race |
| deterministic hash of repo + worktree + role | nobody; two paths can hash alike, anything can sit on the number | no | ❌ alone; ✅ as the **preferred** number (stable URL), never as the claim |
| lease registry (`any-lease`, a lock file with pid + start time) | cooperating processes only | no: a Docker container, an AirPlay receiver (macOS holds 5000 and 7000 here) or a test's port-0 bind has never heard of the registry | ❌ as the claim; ✅ for liveness of the record |
| `SO_REUSEADDR` on the service's own bind | the kernel, for `TIME_WAIT` only | no: it lets a restarted server rebind past its own dying connections; it reserves nothing between the close and the bind | ❌ as a claim; it is already set by `bind_loopback`, uvicorn and Node, and is why the wildcard row below succeeds |
| **bind and hold**: the session process binds the listening socket, keeps it open for its whole life, and hands the descriptor to the service | the kernel, **for that exact address** | yes for `127.0.0.1:P`; see the measured limits | ✅ the claim |

Measured here (macOS 27.2, Python, a listener held on `127.0.0.1:P`; the holder with and without `SO_REUSEADDR` gives the same result):

| foreign bind | result | what it means |
|---|---|---|
| `127.0.0.1:P`, plain, `SO_REUSEADDR` or `SO_REUSEPORT` | refused | the hold works for the address itself |
| `0.0.0.0:P` plain | refused | |
| `0.0.0.0:P` with `SO_REUSEADDR` (what `vite --host`, uvicorn `--host 0.0.0.0` and Docker do) | **succeeds** | a wildcard listener can sit beside ours. A connection to `127.0.0.1:P` still goes to the more specific socket (BSD rule; **not measured here**, B1 proves it) |
| `[::1]:P` and `[::]:P` | **succeeds** | IPv6 loopback is a separate address. `localhost` resolves to `::1` first on this Mac: a client told `localhost:P` can reach a foreign server |

So the claim is: **no other process can receive a connection made to `127.0.0.1:P`**. Two rules follow, and both are rows or contract:

- Every url the session prints, records or puts in the environment is the literal `127.0.0.1`. `localhost` is refused in every dev surface.
- The session also binds `[::1]:P` and does **not** listen on it: a foreign `::1` bind is refused, a client that tries `::1` gets a refusal at
  once and falls back to IPv4. Untested; a B1 scenario. If it misbehaves, drop it and keep the first rule.

The design:

1. A **dev session** is one supervisor process per worktree. It binds one listening socket per service on 127.0.0.1 and never closes them while it lives.
2. The number it asks for first is **preferred = 21000 + hash(repo root, worktree path, role) mod 8000**. The kernel's answer is the truth: on
   `EADDRINUSE` it takes the next number. Range 21000-28999 is below the macOS ephemeral range (49152-65535, read from sysctl), so port-0 binds
   and outbound connections of other programs never land in it; the listeners seen here on 5000, 7000, 7842, 7899, 8200 and 3100 are outside it.
3. A service started with `listen = "fd"` inherits the descriptor. Restarting that service closes nothing: the supervisor still holds the
   socket, connections queue in the backlog during the restart, the port **cannot** be taken. Point (4) is removed, not mitigated.
   The cost: while a backend is down or crash-looping, a request **hangs** in the backlog instead of being refused. `status` must say
   `down`, and the supervisor closes and re-holds nothing; the proxy's timeout is what the page sees.
4. Because the backend's port cannot change during a session, the frontend gets it **once**, as an environment variable at start. "Hot update of
   the proxy target when the backend moves" is the wrong requirement: make the move impossible instead.

What accepts a descriptor (read in source, each still needs its contract test, B1):

| server | how | status |
|---|---|---|
| stdlib `http.server` (FDA) | `socket.socket(fileno=fd)`, then build the server with `bind_and_activate=False` | standard library behaviour; FDA's `serve/cli.py` needs a 5-line `--fd` branch |
| uvicorn (ogy, FastAPI repos) | `uvicorn --fd N` (`main.py:78`); or in-process `server.run(sockets=[sock])`, which `any-local-service` `serve.py:47` already does | `config.py:586` wraps the fd as `AF_UNIX`, a wrong label for a TCP socket; known to work, **untested here**: the first contract scenario |
| uvicorn `--reload` | the reload parent binds once and passes the same socket to every child (`main.py:626-627`, `basereload.py:83,99`) | a code reload never frees the port, with or without us. Only a full stop/start does, which the held fd covers |
| Vite | no fd option in the CLI | `listen = "port"`: `--port <n> --strictPort`, see below |

A descriptor must survive every wrapper between the supervisor and the server: `uv run`, `pnpm exec`, and a Python wrapper such as FDA's
`guard.py` (`subprocess` closes every descriptor above 2 unless it is in `pass_fds`). None of the three is verified: a B1 scenario each. A
wrapper that drops it is a refused spec, not a silent fallback to a port.

Vite is the one cooperative case. The supervisor reserves the number by holding a bound socket, closes it, starts Vite on it at once, and on
`EADDRINUSE` takes the next number and rewrites the record. The window is milliseconds and the damage is bounded: nothing else is told Vite's
port (the browser is opened from the record, written only after Vite answers). A stolen backend port is a correctness bug; a moved frontend
port is a different URL. Vite restarts itself in-process on a config edit, re-listening on the same number: the same small window, same bound.

HMR needs no port of its own: Vite serves the HMR websocket on the dev server's port unless `server.hmr.port` is set, and 24678 is used only in
middleware mode (`config.js:20618-20623`). Rule for the row: **never set `server.hmr.port`**.

## 3. How the frontend finds its backend, and the cross-connection cases the request misses

- The browser talks to **one origin**: Vite. The app calls relative paths (`/api/...`); Vite proxies them. The backend's port never reaches the
  browser or a committed file. FDA already works this way (`dev-server.mjs:27`).
- Vite's node process reads `DEV_<NAME>_URL` (e.g. `DEV_API_URL=http://127.0.0.1:21734`) from the environment the supervisor gives it, at
  start. FDA's `DEV_PY_PORT` (`dev-server.mjs:13`) is the same idea with a repo-local name.
- vite 7.3.8's proxy has no per-request `router` option (one grep of the bundled `config.js` for a proxy `router` found none; not proven absent), so a moving target would need a custom
  middleware. Not needed: the target does not move.
- The proxy is more than a port. FDA's rewrites `Origin` so the backend's Host/Origin guard passes (`dev-server.mjs:18-22`). Any backend with
  such a guard needs it. The wiring row checks "target comes from the env variable", it cannot check the guard: that stays the repo's.

Cases nobody asked about, each a real cross-connection:

| case | what happens | answer |
|---|---|---|
| **stale browser tab** | a tab left open on a dead session's port. Another worktree later takes that port; Vite's HMR client reconnects and full-reloads **into the other project** | the preferred port is a hash of the worktree: a dead worktree's number is asked for first only by that worktree. Random ports make this likely; this is the real argument for the hash |
| **localStorage** | keyed by origin, port included. A random port wipes dev state on every restart, and a reused port hands project A's stored tokens to project B's page | same: stable preferred port per worktree |
| **cookies** | **not** isolated by port. Every dev server on 127.0.0.1 shares one cookie jar: project A's `session` cookie is sent to project B | per-worktree hostname `<name>.localhost` (B7). `getaddrinfo("foo.localhost")` resolves on this Mac, but to `::1` first, and Vite on `--host 127.0.0.1` does not listen there: untested in Safari, kept out of v1 |
| **orphans** | the supervisor is `kill -9`ed; children keep running. If the orphan backend later dies, its port is free while the orphan Vite still proxies to it | children must die with the supervisor (a parent-death watcher, as `any_proc.testing` has for tests), and the next `up` reaps orphans by pid + start time (`any_supervise.reap_orphans`), never by name |
| **absolute URLs in frontend source** | `fetch("http://localhost:8000/...")` bypasses the proxy and reaches whatever is on 8000 | a row (section 6) |

## 4. The command, its output, the registry

One engine, always a detached supervisor; the foreground form is the same thing with logs attached. Verbs through one recipe:

| command | does | prints |
|---|---|---|
| `just dev` | up, then follow logs; Ctrl-C stops the session (human) | the block below, then prefixed log lines |
| `just dev up` | up, wait until every service is ready, return (agent) | the block below, exit 0; on failure the last 15 log lines of the service that failed, exit 1 |
| `just dev status [--all] [--json]` | this worktree, or every session of this user | one row per service |
| `just dev open [service]` | open the primary URL in the browser | the URL |
| `just dev restart <service>` | stop and start one service; held sockets stay | one line |
| `just dev stop` | stop the session, release the sockets | one line |
| `just dev logs <service> [-n N]` | last lines of one log | the lines |

`up` when a session is already live prints the same block and exits 0 (idempotent: an agent never needs to ask first). Output, the whole of it:

```
dev: fda-docs-agent @ intelligent-cray (up 3 s)
  web  http://127.0.0.1:21412/   ready   <- open this
  api  http://127.0.0.1:21734/   ready
logs: .cache/dev/logs/   stop: just dev stop
```

Registry, under the constitution's "files are truth; indexes are derived":

- **Truth**: two files in `<worktree>/.cache/dev/` (ignored by git). `session.lock` is a `process-lock` the supervisor holds: the kernel drops
  it when the supervisor dies, `kill -9` included, so alive = the lock is held, no pid guessing. `session.json` is the record (repo, worktree,
  per service: url, state, pid and start time, log), rewritten atomically (`atomic-io`) on every change. They are two files because
  `process-lock`'s holder `meta` is written once at acquire (`__init__.py:213-218`) and the record changes on a restart and on a moved Vite port.
- **Index**: `~/.local/state/any-dev/sessions/<hash of worktree path>` (`app-dirs`), one small pointer file per session holding the worktree
  path. `status --all` reads each pointer, then the two truth files it names. A pointer whose lock is gone or not held, or whose worktree folder
  no longer exists is **deleted on read**: a stale entry costs one `stat` and dies the first time anyone looks.
- A sandboxed tool that cannot write outside the worktree loses the pointer only: the session works, `status` in the worktree works,
  `--all` misses it and `up` says so in one line.
- Health in `status` is probed live (the readiness URL), never stored.

From anywhere: `just dev` exists only in a repo that has `.config/dev.toml`. The user-level entry is the package's console script, `any-dev`,
installed once as a uv tool from the shelf tag: `any-dev status --all`, `any-dev open <session>`, `any-dev stop <session>`. A session is named
`<repo>@<worktree folder>`, printed in every status row; any unique prefix selects it.

What a human sees: `any-dev status --all` from any folder is the answer for v1. A page comes later and it is **not** the board on 3100: that
port is task-loop's dashboard (outside this repo; a request can be filed, nothing built here) and blueprint's `just tasks` (per repo, beads only).
A sessions page is a derived view of the same index and is worth building only after the table has been used for a week.

Security: every socket is bound by the supervisor on 127.0.0.1; a service never binds for itself in `fd` mode. Vite gets `--host 127.0.0.1`.
The rows refuse `0.0.0.0`, `--host` with no value, and `server.host: true` in a dev config.

Hot reload:

- Frontend: Vite HMR, unchanged.
- Backend that reloads itself (`uvicorn --reload`, watchfiles when installed): let it; the socket is inherited by the reload parent.
- Backend that does not (FDA's stdlib server): `restart_on = ["backend/src/**/*.py"]` in the service's declaration; the supervisor polls mtimes
  (the donor's 0.4 s poll with a 0.15 s settle, `dev.py:39-40`) and restarts that service on the held socket. `stat`, not `open`: the
  Defender cost per file open does not apply.
- After a backend restart the page should reload: the supervisor touches `.cache/dev/reload`; a repo that wants it adds that file to
  Vite's watcher (FDA does this with `dev.json`, `shell-plugin.mjs:5`).

## 5. Reference tools: adopt or not (ADR 0006: only if DEEP, STABLE, WINS)

All from memory, none installed or fetched; every "does" cell is **untested**.

| tool | does | verdict |
|---|---|---|
| foreman, honcho, overmind | run a Procfile; give each process a `PORT` from a base plus a step; overmind needs tmux | ❌ a fixed base collides across worktrees by design; no registry, no held socket, no readiness |
| mprocs | a terminal UI over several commands | ❌ no ports, no detach, nothing for an agent |
| process-compose | processes with dependencies, readiness probes, restart policy, a TUI and a REST API | ❌ now. The closest on the process half and DEEP there, but it allocates no ports, holds no sockets and knows no other worktree: it wins nothing on the three points that are the request. One more pinned binary per repo |
| tilt | a dev loop for Kubernetes workloads with live update | ❌ wrong weight class for two local processes |
| devbox, devcontainer | an isolated environment per project; a container has its own network namespace | ❌ would end port collisions, at the price of file-watch latency through Docker on a Mac and a VM's RAM times the worktree count (57 listed in human-qol.md) |
| portless | a local proxy that gives each app a stable `name.localhost` URL and a random port behind it | ❌ adopt (Node, young). ✅ the idea: it is B7, and it is the only cure for the shared cookie jar |
| worktree managers with a port-from-branch hash | a deterministic port per worktree, handed to hooks | ❌ adopt. ✅ confirms the preferred-port hash; none holds the socket |

Nothing adopted. The process half is already on the shelf (next section), and the socket half is 60 lines no tool above has.

## 6. The split

### (a) Shelf: `any-dev`, the thing is a `DevSession`

Why not an extension of `any-supervise` (ADR 0007 asks): neither contract is a superset of the other. `any-supervise` has **no supervisor
process** by design (detached workers, state files, a timer runs `up`), replicas, version staleness and `roll`; a dev session exists to **hold
descriptors**, which needs a living holder, and has readiness, URLs and restart-on-change. Merging would force a holder process on a package whose
point is not to have one. `any-dev` composes instead, each claim checked in source:

| piece | from | checked |
|---|---|---|
| bind on loopback, port 0 or a number, `SO_REUSEADDR` | `async_scope.asgi.bind_loopback` (`asgi.py:52`; base async-scope is dependency-free, uvicorn is imported lazily) | `hold()` is `bind_loopback` plus the walk from the preferred number plus the `::1` guard. It does not re-implement the bind. If importing an `asgi` module for a socket reads badly, B1 moves `bind_loopback` down, it does not copy it |
| spawn with inherited descriptors, stop a tree, pid + start identity | `stream-proc` (`runner.py:108` `pass_fds`) | `spawn_detached` closes every descriptor (`detach.py:54`): the **supervisor** is started detached, its services are started by it with `pass_fds` |
| keep one service alive: probe, start timeout, restart budget, backoff | `any_proc.supervise.Supervisor` | its `spawn` is a callable (`supervise.py:82`), so the fd-passing spawn fits without a change |
| liveness | `process-lock` | liveness only, see section 4 |
| record, pointer | `atomic-io`, `app-dirs` | |

Not `any-local-service` either: that is one process serving **its own** ASGI app (token gate, readiness stages, an endpoint file for its
lifetime). A dev session is the parent of foreign commands. ogy's `serve` keeps using it and receives the held socket through
`server.run(sockets=[sock])`, which it already calls. `any_supervise.reap_orphans` is reused or
moved down to `stream-proc` if the import direction objects. Stdlib plus those; POSIX only.

API sketch:

```python
spec = any_dev.load_spec(path)                    # .config/dev.toml
session = any_dev.up(spec, root=worktree)         # idempotent; returns when every service is ready
session.services                                  # (Service(name, url, state, pid, log), ...)
any_dev.status(root) -> Session | None            # reads the lock file, takes no lock
any_dev.sessions(env, home) -> tuple[Session, ...] # the index, pruned on read
any_dev.restart(root, "api"); any_dev.stop(root)
any_dev.preferred_port(repo, worktree, role) -> int   # pure
any_dev.hold(preferred) -> socket.socket              # bind_loopback + walk + ::1 guard; non-inheritable until handed over
python -m any_dev up|status|open|restart|stop|logs
```

```toml
# .config/dev.toml: the whole of what a repo writes
[[service]]
name = "api"
cwd = "backend"
command = ["uv", "run", "--frozen", "uvicorn", "app.main:app", "--reload", "--fd", "{fd}"]
ready = "/healthz"

[[service]]
name = "web"
cwd = "frontend"
command = ["pnpm", "exec", "vite", "--host", "127.0.0.1", "--port", "{port}", "--strictPort"]
needs = ["api"]          # started after api is ready; receives DEV_API_URL
primary = true

# optional, session-wide
[session]
before = ["python3", "-B", "backend/tools/dev_seed.py"]   # one command, run to the end before any service starts
max_rss_mb = 4096                                          # the whole tree; a breach stops the session and says so
```

`{fd}` in a command means `listen = "fd"`, `{port}` means `listen = "port"`; a command with neither is refused. Every service also receives
`DEV_SESSION` (an id), `DEV_<NAME>_URL` for each `needs`, and `PORT`.

`max_rss_mb` is extracted from FDA's `guard.py`, which today wraps `just dev` with a 4 GB cap after a jsdom suite reached 130 GB
(`.config/blueprint.toml` overrides). A detached supervisor escapes a wrapper around the recipe, so the cap moves into the one process that
already polls its tree. `before` is one command, not a task runner: it exists so FDA's seeding has a place.

Contract scenarios, numbered, each owned by one bead:

1. (B1) Given a socket is held on `127.0.0.1:P`, when a foreign process binds `127.0.0.1:P` with any of plain, `SO_REUSEADDR`, `SO_REUSEPORT`, then the bind is refused.
2. (B1) Given a held `127.0.0.1:P` and a foreign listener on `0.0.0.0:P`, when a client connects to `127.0.0.1:P`, then the holder's service answers.
3. (B1) Given the `::1` guard is on, when a foreign process binds `[::1]:P`, then it is refused, and a client of `localhost:P` reaches the holder's service.
4. (B1) Given the preferred port is taken by a foreign process, when `hold` runs, then the next number is bound and returned.
5. (B1) Given `uvicorn --fd` is handed a TCP listening socket, when a request arrives, then it is answered (the `AF_UNIX` label question).
6. (B1) Given a stdlib `http.server` child is handed the descriptor through each of `uv run`, `pnpm exec` and a Python wrapper using `pass_fds`, when a request arrives, then it is answered.
7. (B2) Given a session is up, when `restart api` runs while a foreign process retries binding the api port in a loop, then the foreign bind never succeeds and the api url is unchanged.
8. (B2) Given two worktrees of one repo, when both run `up`, then all four urls differ and each web service's `DEV_API_URL` is its own api's.
9. (B2) Given a session is up, when `up` runs again, then no process is started and the same urls are printed.
10. (B2) Given the supervisor is killed with SIGKILL, when 2 s pass, then no service process is alive.
11. (B2) Given a recorded pid now belongs to another process, when `stop` runs, then that process is not signalled.
12. (B2) Given a service never becomes ready, when the start timeout passes, then `up` exits 1 with that service's last log lines and nothing is left running.
13. (B2) Given a command with `--host 0.0.0.0`, with `localhost`, or with neither `{fd}` nor `{port}`, when the spec loads, then it is refused.
14. (B2) Given the session's tree passes `max_rss_mb`, when the supervisor next polls, then every service is stopped and `status` names the breach.
15. (B4) Given a dead session's files, when `status --all` runs, then the entry is absent and its pointer file is gone.
16. (B4) Given `restart_on` matches an edited file, when it is saved, then that service alone restarts and its url is unchanged.

Deliberately **not** in it:

- No task runner: no "on change run this command". FDA's prepare/render on change stays FDA's, as a third service (`watch`) that is its own script. Adding it makes a small Tilt; refuse until two repos ask.
- No reverse proxy, no hostnames, no TLS (B7 decides).
- No knowledge of uvicorn, Vite, uv or pnpm: commands are argv.
- No container, no env-file loading, no secrets, no seeding of data.
- No log UI: files plus `logs`.
- No login-time start (`launchd-agent` is for services that outlive a session).
- No auto-restart of a crashed service beyond the restart budget: a crash loop is reported, not hidden.

### (b) Blueprint: renders and judges

| piece | what | born |
|---|---|---|
| recipe part `dev.just` | `dev *args: uv run --frozen --project <the python module> python -I -m any_dev {{ args }}`, rendered only when `.config/dev.toml` exists; the module path comes from `[[module]]` (FDA: `backend`); bare `just dev` = up + follow. A repo's own `dev` recipe is then a shadow (`gate.recipe-shadowing`): FDA deletes its recipe at B3, it does not waive the row | with B5 |
| row `dev.session-declared` | a repo with a python module and a node module whose folder has `vite.config.*` has `.config/dev.toml` with one service each, and `any-dev` in that python module's dev dependency group (git tag source, like `blueprint`). Fix: write the file from the detected modules, entry commands proposed, owner or agent confirms | provisional |
| row `dev.no-fixed-port` | fails on a literal port, or the word `localhost` in a url, in a **dev** surface: a `[[service]]` command, `server.port` / `server.hmr.port` / a proxy `target` literal in any `vite.config.*` or Vite dev config, `http://(localhost\|127.0.0.1):\d+` in frontend `src/`, `--port \d+` in a `dev`-named just recipe or package.json script. Scope is dev surfaces only: FDA's shipped `DEFAULT_PORT = 47800` (`serve/cli.py:41`) and a2kay's 7842 are product behaviour for a one-per-user service and are not judged | provisional |
| row `dev.proxy-from-env` | a Vite config that has `server.proxy` takes each target from `process.env.DEV_*_URL` | provisional |
| row `dev.loopback-only` | no `0.0.0.0`, bare `--host`, or `host: true` in a dev surface | provisional |
| row `dev.state-ignored` | `.cache/dev/` is ignored by git | provisional |
| agent doc line | in the managed AGENTS.md region: "Run the app: `just dev up` (prints the urls; `just dev stop` when done). Never start a server another way, never pass a port." | with B5 |
| own defect | `tasks port="3100"`: the board is blueprint's own process, so it needs no handoff. B0: it binds for itself, walking on from 3100 when taken, and writes and prints its url. After B1 the start number becomes `preferred_port` | B0 |

All five rows are born `provisional`, like the vite profile ("extracted, not invented", one consumer): FDA is the only repo with a dev mode
today. They harden when a second repo (ogy) passes them.

Blueprint does **not** run the servers: the recipe calls `any_dev` directly. Blueprint is the judge; a judge that is also the process
supervisor cannot be swapped out, and a blueprint upgrade should never be able to break `just dev`.

### (c) What the consumer still writes

- `.config/dev.toml`: one entry command per service (blueprint's fix drafts it), and the `any-dev` dev dependency in the python module's `pyproject.toml`.
- The Vite proxy block: which paths go to the backend is domain knowledge; about six lines reading `process.env.DEV_API_URL`.
- A server that is not uvicorn: an `--fd` branch (five lines for stdlib `http.server`).
- Anything of its own: FDA's seeding, prepare and render.

"Nothing but an entry command" is reachable for uvicorn + Vite with relative API paths. It is not reachable for FDA: about 150 lines of
`dev.py` go, about 240 stay, because they are the product's.

### (d) Beads, in order; each slice delivers alone

| # | bead | size | acceptance | scenarios |
|---|---|---|---|---|
| B0 | **defect**: `just tasks` hard-codes 3100 | S | two worktrees run `just tasks` at once, each gets its own url, printed and in `.cache/tasks-board.url`; `tasks-stop` still stops only its own | Given 3100 is taken, when `just tasks` runs, then the board answers on another port and prints it |
| B1 | `any-dev` ports: `preferred_port`, `hold`, the `::1` guard, fd handoff | S | scenarios 1-6 green with real children; a red 3, 5 or 6 changes the design before B2 starts | 1-6 |
| B2 | `any-dev` session: spec, `up`, `stop`, `restart`, `status`, readiness, `needs`, `before`, `max_rss_mb`, the lock and the record, orphans die with the supervisor | M | scenarios 7-14 green; `up` on a live session returns in under 1 s | 7-14 |
| B3 | FDA moves onto it (first consumer; `any-dev` earns its place here or is removed) | M | `backend/tools/dev.py` loses `free_port`, `stale_cleanup`, `stop_group`, `spawn`, `wait`, `write_record`; its watcher calls `any_dev restart api`; `serve.py` has `--fd`; the root `dev` recipe and the `guard.py` wrapper around it are gone, `max_rss_mb = 4096` is in the spec; `just dev up` returns with two urls | Given two FDA worktrees are up, when a decision is saved in one page, then only that worktree's `decisions.json` changes |
| B4 | the index, `status --all`, the `any-dev` console script with a session selector, `open`, `logs`, `restart_on` | M | scenarios 15-16 green; `any-dev status --all` from `$HOME` lists both FDA worktrees; `any-dev open fda` opens the one match and refuses two | 15-16 |
| B5 | blueprint: `dev.just` part, the five rows, the AGENTS line, the draft fix | M | FDA audits green on all five; a fixture repo with `server.port: 5173` fails `dev.no-fixed-port` naming file and line; FDA's `DEFAULT_PORT` does not fail it | Given a vite config with a literal proxy target, when the audit runs, then `dev.proxy-from-env` fails and names the line |
| B6 | ogy gets a dev mode (second consumer; the rows harden or are rewritten) | M | `just dev up` in ogy serves `ui/` through Vite HMR with the API proxied to `ogy serve` on a held socket; ogy's CSP and token gate pass through the proxy or the gap is written down | Given ogy's page is open, when a `.tsx` file is saved, then the page updates without a reload |
| B7 | per-worktree hostnames (`<name>.localhost`), only if decision 3 says yes | L | two worktrees' cookies do not mix, proven in Chrome and Safari | Given two worktrees set a cookie of one name, when each page reads it, then each sees its own |

Order: B0 → B1 → B2 → B3 → B4 → B5 → B6. B3 before B5 on purpose: rows written before a consumer has lived on the package are invented, not
extracted. B0 depends on nothing (it does not wait for `any-dev`) and can go first today.

### (e) Owner decisions (three; everything else is decided above)

1. **Where the session's state lives in a repo that already has a dev folder.** FDA keeps real client data, the Confluence token and the
   session files together in `.dev/`; this design puts session files in `.cache/dev/`. Options: (a) `.cache/dev/` everywhere, FDA's `.dev/`
   keeps data only; (b) the spec names the folder. Recommended: (a), one place an agent looks in every repo. His because `.dev/` was his
   decision of 2026-12-18 and holds data he seeds by hand.
2. **Idle sessions.** Agents will leave stacks running in many worktrees; each is a Vite (about 150-300 MB) plus a backend. Options: (a) an
   agent-started session (`up` with no terminal) stops itself after 2 h; (b) nothing, `status --all` shows age and he stops them; (c) worktree
   removal stops its session. Recommended: (a) + (c). This is his because it decides whether a preview he opens tomorrow is still there.
3. **Per-worktree hostnames (B7).** Without them every local project shares one cookie jar on 127.0.0.1. Recommended: no for now; put the
   cookie rule in the doc ("name dev cookies per project") and build B7 only when a cross-project login bug is seen once.

## 7. Risks, ranked

1. **Idle RAM.** 57 worktrees; ten forgotten sessions is 2-4 GB. Unbounded without decision 2. Most likely to hurt first.
2. **`uvicorn --fd` with a TCP socket** is unproven here (`AF_UNIX` label in `config.py:586`). If it fails: run uvicorn in-process through a
   three-line launcher with `server.run(sockets=[sock])`, which `any-local-service` already proves, at the cost of `--reload` (then
   `restart_on` does the reloading). Scenario 5 settles it, and scenario 6 settles the wrappers, before anything is built on either.
3. **The hold is per address, not per port** (measured, section 2): a wildcard or IPv6 listener can share the number. Safe only while every
   client uses the literal `127.0.0.1`; one `localhost` in a config reopens the cross-connection. The row and the `::1` guard carry this.
   **Vite's cooperative window** is the second soft spot. Small and bounded, but it is the one place the design is not kernel-enforced. Do not oversell it as race-free.
4. **Scope creep into a task runner.** FDA's prepare/render on change will ask for it at B3. Hold the line: a third service, FDA's own script.
5. **A sandbox that cannot write the index.** `status --all` silently incomplete. Mitigated by the one-line notice at `up`; not solved.
6. **Rows invented from one consumer.** Kept provisional; B6 is the test. If ogy needs a different shape, the rows change, not ogy.
7. **Orphan handling on SIGKILL** depends on a watcher process per session: one more small process per stack, and its own failure modes.
8. **Hash collisions** between two worktrees: harmless (the kernel refuses, the next number is taken), but the "stable URL" promise is then
   order-dependent for those two. Probability per pair 1/8000.

## 8. Where the request is wrong

- ❌ "Does FastAPI have the same strategy as Vite (try ports until one is free)?" Wrong target. Vite's strategy is the weak one: it finds **a**
  port, tells nobody, and the number moves on the next run. uvicorn can do it too (`--port 0`). Neither answers "is this my backend". Holding the
  socket does.
- ❌ "Hot update of the frontend when the backend restarts on a new port." Do not build it; make the port unable to change.
- ❌ FastAPI as the standard backend. Neither priority repo uses it and FDA refused it with reasons. A blueprint row that assumes uvicorn would
  fail the two repos it is meant for.
- ❌ A status page first. A table from any folder answers "what runs where"; a page is a second surface to keep alive, on a port, which is the
  problem being solved.
- ✅ One command, small output, stable urls, visible from anywhere: right, and FDA's `just dev` shows the shape works. The generic half of it
  belongs on the shelf now, before ogy writes a second copy.
