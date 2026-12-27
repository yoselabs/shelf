# any-sandbox

**Stop re-deriving the sandbox profile.** Run a command that may write in the folders you name, cannot read or write the
credential paths you name, cannot reach the network unless you turn it on, and gets only the environment variables you allow. On a machine that
cannot enforce that, it refuses with `UnenforceableError` and runs nothing: there is no open fallback.

```python
from child_env import build_env

from any_sandbox import Box, UnenforceableError, credential_paths, run

box = Box(writable=(work,), hidden=credential_paths(Path.home()))
try:
    done = run(box, ["make", "test"], env=build_env(os.environ, allow=("GIT_*",)), cwd=work)
except UnenforceableError as e:
    print("cannot sandbox here:", e.reason)
```

Default view: `run(Box(writable=..., hidden=...), argv, env=...)`: write only there, no network, hidden paths unreadable.
Opt-ins: `frozen` (read-only inside a writable parent), `reopened` (a cache kept under a hidden folder), `temp=False`,
`network="on"` (a dependency install).

- `Box(writable, hidden=(), frozen=(), temp=True, reopened=(), network="off")`: absolute folders. `frozen` stays
  read-only even under a writable parent or the temp folders (except inside `writable`). `temp=False` makes the shared temp
  folders read-only too. `reopened` is read-write even inside a hidden folder. `.env` and `.env.*` files are always hidden;
  `.env.example`, `.sample`, `.template`, `.dist` stay readable. `network` is `"off"` or `"on"`, nothing between: `"on"` is
  the whole network, there is no host allow-list.
- `check() -> str | None`: why this machine cannot enforce a box, or None. It runs a real no-op under `sandbox-exec`; nothing
  is cached, hold the answer. `require()` raises `UnenforceableError` instead.
- `wrap(box, command) -> argv` (checks the machine first) for a caller that spawns itself; `profile(box) -> str` for one that
  writes the profile into a script: it is pure and runs nothing, so pair it with `check()`.
- `run(box, command, *, env, cwd, timeout)` captures output and gives the child exactly `env`. Build it with
  `child_env.build_env` (an allow-list); this package does not import child-env, so the caller's own env never leaks by accident.
- Who gets which folders and credentials is the caller's policy. `credential_paths(home)` is only a starting list.

## Known limits (read before trusting it)

- **macOS only**, through `sandbox-exec`, which Apple marks deprecated but still ships. Linux and Windows: `UnenforceableError`.
- **A deny-list**: it is open by default and closes what it names. A credential path nobody listed is readable. Reads outside
  `hidden` are not confined at all: a command can read any other file the user can. There is no read allow-list.
- **Network**: with `network="off"` remote IP traffic is denied; `network="on"` allows all of it, so a command that can
  read a file can also send it anywhere. Local sockets (Unix domain, loopback to a listening local service) are not part
  of that rule; a sandboxed command can talk to a local daemon such as the ssh agent socket if the env hands it the path
  (the allowlist env drops `SSH_AUTH_SOCK`).
- **Writes**: with `temp=True` the shared temp folders are writable by every process on the machine, so a sandboxed command
  can leave files there that others read. `/dev` stays writable.
- **Not hostile-tested.** The tests prove the profile denies what it names for ordinary commands. It has not had an
  adversarial trial (symlink tricks, hard links, `mach` services, a child that asks another process to do the read).
  Do not trust it with publish credentials until it has.
