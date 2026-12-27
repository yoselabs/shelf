# any-proc

**Stop caring how a child process is started, limited, read back and kept alive.** Five
modules, imported by name; stdlib plus `stream-proc`, POSIX.

## `any_proc.run` — run a child once

```python
from any_proc.run import ArgsError, Limits, call

out = call(
    [sys.executable, "-m", "my_worker", "job.py"],
    args={"path": "raw/x.pdf"},          # a JSON object on stdin, at most 64 KiB encoded
    env=env, timeout=600,
    limits=Limits(memory_bytes=2 << 30, file_size_bytes=512 << 20, process_headroom=256),
    grace=5,                             # SIGTERM to SIGKILL at the timeout
)
out.result      # the JSON object on the child's last marked line, or None
out.timed_out   # True: its whole tree was stopped at the timeout, returncode is None
out.survivors   # pids of its tree still alive after that stop (normally ())
out.returncode, out.stderr, out.duration_ms
```

The child side, in the same package so the marker is spelled once:

```python
from any_proc.run import emit, read_args

args = read_args()                      # None when nothing was sent
emit({"status": "success", "result": do(args)})
```

- **Arguments are checked before anything spawns.** A non-object, an unserializable value
  or a payload over `max_args_bytes` raises `ArgsError`; no child runs. `read_args` raises
  it too for stdin that is not a JSON object.
- **The process limit is headroom.** `RLIMIT_NPROC` counts every process (macOS) or thread
  (Linux) of the user, not the child's own, so a fixed total fails any fork on a busy
  machine. The cap is the user's count at spawn plus `process_headroom`; the count is read
  in the parent before the fork. If it cannot be read, the limit is left as inherited.
- **Limits are set by a small launcher, not in the forked parent.** With `limits`, the child starts as
  `python -I -c <launcher> <caps> <argv...>`: the launcher sets the limits and then replaces itself with the command
  (`exec`), so the command keeps the child's pid. A command that does not exist then fails inside the child (non-zero
  exit, the reason on stderr) instead of raising `FileNotFoundError` in the caller. Without `limits` nothing is added.
- **Limits are best-effort where the OS refuses them.** macOS reports `RLIMIT_AS`'s hard cap
  as infinite and refuses a finite one; the spawn goes ahead without it. A limit never
  raises a hard cap.
- **A timeout stops everything the command started.** The child leads a session of its own
  (`start_new_session`); at the timeout, or when an exception unwinds the wait (Ctrl-C), its
  whole tree is stopped with `stream_proc.stop_tree`: SIGTERM to the group and to descendants
  that left it, `grace` seconds, SIGKILL, a proof nothing lives. A grandchild holding the
  pipes open cannot keep `call` waiting; `stderr` is what was written until the stop, read for
  at most `drain` seconds (2). What still lives comes back in `Outcome.survivors`. As a
  session leader the child has no controlling terminal and gets no Ctrl-C of its own. A
  command that exits in time is not swept: what it left running stays.
- **A child's failure is a value.** No result, a non-zero code or a timeout come back in the
  `Outcome`; only bad arguments raise.

## `any_proc.supervise` — keep one child alive

```python
from any_proc.supervise import Health, State, Supervisor, rotate_log

sup = Supervisor(spawn, probe, classify_exit=classify, startup_timeout=300)
sup.start()      # spawn, poll the probe until up, or settle down with a reason
sup.supervise()  # the timer step: read health, respawn a recoverable death
sup.stop()       # terminate(), kill() after the wait: the child `spawn` returned, not its tree
sup.state, sup.reason, sup.version, sup.terminal
```

- **A probe answers with `Health`.** `"up"`, `"starting"` and `"down"` are the supervisor's. Any other
  status is terminal: a verdict no respawn changes (a lock another owner holds, a version
  others are attached to). The supervisor stops touching the child and keeps the name in
  `sup.terminal`. `classify_exit(code)` is where an exit becomes terminal.
- **Answering but not ready is `starting`, waited for however long it takes.** `start` returns
  at once on it, and `supervise` neither kills nor respawns it: a server pulling gigabytes of
  models is slow, not dead. `startup_timeout` bounds only the silence before a first answer.
- **Alive but silent is `unresponsive`, never respawned.** A second child next to a live one
  could only fight it for what it holds.
- **Respawns are bounded.** Capped exponential backoff, and at most `restart_budget`
  respawns per `restart_window`; an exhausted budget settles `down` with the count. A
  healthy `up` forgives the past.
- **`start` never raises** and never spawns over a live child.
- **`stop` reaches only the child `spawn` returned.** The supervisor calls `terminate()`, then `kill()`
  after `stop(timeout=10.0)` seconds, on that one process. For a child that starts others, `spawn` owns the
  group: start it as a session leader and return a `Child` whose `terminate` and `kill` signal
  the group (`os.killpg`), or stop the tree afterwards with `stream_proc.stop_tree`.
- `rotate_log(path, keep=2)` rolls `log` to `log.1`, `log.2` before a run opens it fresh.

## `any_proc.testing` — a test's child dies with the test

**Value: no server a test started outlives the run.** A test child that survives a SIGKILL, a crashed xdist worker or a closed
terminal keeps its port and its files for days (a2kay-71ou); a plain `Popen` plus a fixture finalizer cannot help, because
the finalizer never runs.

```python
from any_proc.testing import kill_group, start_child

child = start_child([sys.executable, "-m", "my_server"], stdout=subprocess.PIPE)
...
kill_group(child)   # SIGTERM to the group, SIGKILL after `grace` (10 s); pipes closed, watcher reaped
```

- `start_child(argv, **popen_kwargs)` — `Popen` as the leader of a new process group, plus a detached watcher that SIGTERMs, then
  SIGKILLs, the group once the test process is gone. A child's own children die with it.
- `kill_group(child, grace=10.0)` — the orderly stop (`stream_proc.stop_tree`); an `atexit` finalizer does it for every child
  still live, so no `ResourceWarning` reaches `filterwarnings = ["error"]`.

### `runnable_tool(name, *, timeout=10.0) -> str | None`

**Value: a test of a host tool skips where the tool cannot start, instead of failing on one worktree.** `shutil.which("pnpm")` finds a
version-manager shim (mise, asdf) that exits non-zero when no version is selected for the folder it runs in. `runnable_tool` finds
the tool, runs `<name> --version` in an empty temporary folder, and returns its path, or `None` when it is missing, fails, hangs
past `timeout` or cannot be executed.

```python
pnpm = runnable_tool("pnpm")
if pnpm is None:
    pytest.skip("pnpm does not start in a plain folder here")
```

The shelf's `tests-probe-host-tools` arch rule flags a test that calls `shutil.which` on a version-manager tool without it.

## cpus

`os.cpu_count()` is the host's: under `cpus: 2` on a 16-core host a thread count taken from it
starts eight threads spin-waiting for two CPUs of quota. `any_proc.cpus` is not about child
processes; it is the host/OS helper that lives here until the package is renamed.

```python
from any_proc.cpus import available_cpus

threads = max(1, available_cpus() // 2)
```

- `host_cpus()` — `len(os.sched_getaffinity(0))` where it exists (Linux); else `os.cpu_count()`
  (macOS, Windows, or a refused call); never below 1.
- `cgroup_quota(cgroup_dir=None)` — cgroup v2 `cpu.max` at the root, else v1
  `cpu.cfs_quota_us` / `cpu.cfs_period_us` in the root, `cpu/` or `cpu,cpuacct/`; rounded up
  (1.5 CPUs is 2). `max`, `-1`, a zero period, garbage or missing files give `None`.
- `Cpus.read(cgroup_dir=None)` — frozen `Cpus(host, quota)`; `.available` is `min(host, quota)`.
- `available_cpus(cgroup_dir=None)` — `Cpus.read(cgroup_dir).available`. The default tree is
  `CGROUP_DIR` (`/sys/fs/cgroup`). Re-read on every call; no cache.

## `any_proc.fakes` — answer children in memory

```python
from any_proc import fakes
import stream_proc

with fakes.install() as procs:                       # a real spawn now fails the test, naming its argv
    procs.fake("just check", fakes.exits(1, "red\n"))
    procs.fake("slow", fakes.takes(120))             # reports 120 s, sleeps none
    result = stream_proc.run(["just", "check"], timeout=60)   # Result(returncode=1, ...)
    stream_proc.run(["slow"], timeout=30)                      # Result(timed_out="wall")
    procs.ran("just check")                          # 1
    procs.check()                                    # fails with every real spawn seen
```

`install()` replaces `stream_proc.run`, `stream_proc.capture`, `subprocess.run` and `any_proc.run.call`, and guards `Popen` and `os.fork`.
Reach the spawns through the module (`stream_proc.run(...)`, `run.call(...)` after `from any_proc import run`): a `from` import taken before `install` keeps the real function.
`install_real()` is for a test whose subject is the process itself: an unregistered command runs for real and
`procs.check_spawned()` fails a test that never spawned. Not included: a capability ratchet (a repo rule) and a git simulator.
