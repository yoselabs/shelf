# any-sandbox

**Stop re-deriving the sandbox profile.** macOS (`sandbox-exec`) and Linux (`bwrap`). Run a command that may write in the folders you name, cannot read or write the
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
- `check() -> str | None`: why this machine cannot enforce a box, or None. It runs a real no-op under `sandbox-exec` (macOS)
  or `bwrap` (Linux, with the same isolation a box gets); nothing is cached, hold the answer. `require()` raises
  `UnenforceableError` instead. On Linux the reason is `bwrap` not installed, or `bwrap`'s own words when it cannot
  make its namespaces (unprivileged user namespaces off, as in many containers).
- `wrap(box, command) -> argv` (checks the machine first, then picks `sandbox-exec` or `bwrap`) for a caller that spawns
  itself. For a caller that writes a script: `profile(box) -> str` (macOS, pure) or `bwrap_args(box) -> list[str]` (Linux,
  reads the disk to see what exists); neither runs anything, so pair them with `check()`.
- `run(box, command, *, env, cwd, timeout)` captures output and gives the child exactly `env`. Build it with
  `child_env.build_env` (an allow-list); this package does not import child-env, so the caller's own env never leaks by accident.
- Who gets which folders and credentials is the caller's policy. `credential_paths(home)` is only a starting list.

## Known limits (read before trusting it)

- **macOS and Linux only.** macOS: `sandbox-exec`, which Apple marks deprecated but still ships. Linux: `bwrap` (bubblewrap)
  must be installed at `/usr/bin/bwrap`, `/usr/local/bin/bwrap` or `/bin/bwrap` (`PATH` is
  not searched) and able to make namespaces; this package installs nothing. Windows and the rest: `UnenforceableError`.
- **Linux fixes the box at launch; macOS judges each path as it is opened.** On Linux the box is a set of mounts made
  before the command starts, from what is on disk then. So, on Linux only:
  - A `hidden` path that does not exist at launch is not hidden if something outside the box creates it later. A
    `writable`, `frozen` or `reopened` path that does not exist at launch is skipped: the command cannot create it.
  - `.env` and `.env.*` are found by walking `writable` and `reopened` at launch (a large cache folder there makes every
    launch slower). A `.env` anywhere else on the disk stays readable, and so does one written into the box after
    launch. A `.env` that is a symlink has its target hidden. The example files are not write-protected.
  - A hidden **file** (`.netrc`, `.claude.json`, a `.env`) becomes readable again if a program outside the box replaces
    it by rename during the run (how most tools save). A hidden folder does not have this problem unless the folder
    itself is replaced. Seen in a trial here; do not rely on a hidden file that something else is rewriting.
  - A hidden folder shows as empty and a hidden file as unreadable, instead of both being denied. A write outside the
    box fails with "Read-only file system", not "Operation not permitted". `/dev` is a fresh minimal one, `/proc` shows
    only the box's own processes, the command starts in its own session, and it dies with the process that started it.
- **A deny-list**: it is open by default and closes what it names. A credential path nobody listed is readable. Reads outside
  `hidden` are not confined at all: a command can read any other file the user can. There is no read allow-list.
- **Network**: with `network="off"` remote IP traffic is denied (Linux: an empty network namespace, so loopback
  services of the machine are out of reach too); `network="on"` allows all of it, so a command that can
  read a file can also send it anywhere. Local sockets (Unix domain, loopback to a listening local service) are not part
  of that rule; a sandboxed command can talk to a local daemon such as the ssh agent socket if the env hands it the path
  (the allowlist env drops `SSH_AUTH_SOCK`).
- **Temp folders**: macOS opens `/private/tmp` and `/private/var/folders`. Linux opens one folder, the caller's own temp
  folder (`tempfile.gettempdir()`, so `TMPDIR` when set, else `/tmp`), read when the box is built; `/var/tmp` is not opened.
- **Writes**: with `temp=True` the shared temp folders are writable by every process on the machine, so a sandboxed command
  can leave files there that others read. `/dev` stays writable.
- **Linux as root**: capabilities are dropped, so the command cannot unmount what hides a path; it still owns root's
  files. Run the caller as an ordinary user.
- **Not hostile-tested.** The tests prove the profile denies what it names for ordinary commands. It has not had an
  adversarial trial (symlink tricks, hard links, `mach` services, a child that asks another process to do the read).
  Do not trust it with publish credentials until it has.
