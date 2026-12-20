# any-dev

**Stop letting a dev server's port be a number another process can take.** A stable preferred port per worktree and role; a
listening socket bound on `127.0.0.1` and held for the whole session; a child started with that descriptor inherited, so
restarting the child never frees the port. The kernel refuses the other claimants; no registry has to be consulted. POSIX only.
Born `candidate`; this is slice B1 (ports and handoff). The session, the registry and the CLI come later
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

Each row is a test in `tests/`; a red one changes the design (`dev-experience.md`, section 6(a), scenarios 1-6).

| # | scenario | result |
|---|---|---|
| 1 | a foreign bind on the held `127.0.0.1:P` with plain, `SO_REUSEADDR` or `SO_REUSEPORT` | green: all three refused with `EADDRINUSE` |
| 2 | a foreign `0.0.0.0:P` listener (`SO_REUSEADDR`) beside the hold; a client of `127.0.0.1:P` | green: the wildcard bind succeeds, and the holder's service answers (also via `localhost`). The other order (wildcard first): the kernel lets a `SO_REUSEADDR` bind sit beside it and would take its loopback clients, so `hold` walks past a number something listens on |
| 3 | the `[::1]:P` guard (bound, not listening) | **red, guard dropped.** It refuses foreign `::1` binds, but a `::1` client is not refused: its connect stalls to its whole timeout (7.8 s of 8 s, against 0.02 s with no guard). `[::]:P` with `SO_REUSEADDR` still binds beside it. The first rule stays: every url spells `127.0.0.1`. Without the guard a foreign `[::1]:P` bind succeeds |
| 4 | the preferred number taken by a foreign process | green: the next number is bound (`> taken`, within the walk) |
| 5 | `uvicorn --fd N` handed a TCP listening socket (`config.py` labels it `AF_UNIX`) | green: the request is answered; the label is cosmetic |
| 6a | stdlib `http.server` through `uv run` | green |
| 6b | the same through a Python wrapper that re-passes the descriptor with `pass_fds` | green |
| 6c | the same through `pnpm exec` | **red.** `pnpm exec` starts its command with descriptors 0-2 only; a server given `--fd` gets `EBADF`. Cause: node's `spawn` with inherited stdio closes every descriptor above 2 (a bare `node` relay shows the same). A service behind pnpm gets a port (`listen = "port"`), not a socket; the design must say so. Skipped only when pnpm or node is not on PATH |
