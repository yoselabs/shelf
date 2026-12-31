# gate-runner

Formerly `any-gate` (renamed 2026-12-01; old `any-gate-v*` tags stay).

**Stop re-running what already passed.** A green result is remembered under a key of exactly what it ran on, so the same
work is not run twice: by a hook, by an agent's manual run, after an amend or a rebase. The key is built by the caller from
whatever its result depends on (file hashes, tool versions, a resolved dependency set); this package never looks inside it.

```python
from pathlib import Path
from gate_runner import Receipts, key

receipts = Receipts(Path(".git/gate-receipts.json"))  # plain JSON, any language can read it
k = key(tests=files_hash, python="3.12.4", resolved=lock_hash)
if not receipts.has("tests", k):
    run_the_tests()  # raises on red: nothing is recorded
    receipts.record("tests", k)  # newest first, 50 kept per name
```

| call | job |
|---|---|
| `key(**parts) -> str` | 32 hex of the canonical hash of the parts; the same parts in any order give the same key; a value JSON cannot say is refused |
| `Receipts(path, keep=50)` | the ledger file; `has(name, key)`, `record(name, key)` |

## The done-gate

**An agent never judges its own work.** `done` is written by one door, after checks run outside the agent; the agent's exit code is not an input at all.

```python
from gate_runner import Claim, Command, DoneDoor, DoneGate

gate = DoneGate(required=["tests", "tree"], checks=[Command("tests", ["pytest", "-q"], cwd=repo, timeout=600), Command("tree", [...])])
door = DoneDoor(gate, write_done)  # write_done(verdict) is the only writer of `done`
verdict = door.finish(Claim(run_id))  # written only if every required check passed; returned either way
```

| call | job |
|---|---|
| `Outcome` | `PASSED`, `FAILED`, `TIMED_OUT`, `UNDEFINED` (a required name with no check) |
| `Command(name, argv, cwd, timeout, env)` | a check that is one command; any `DoneCheck` (a `name` and `run() -> CheckResult`) works |
| `run_suite(required, checks)` | every required name once, in order, into typed `CheckResult`s |
| `DoneGate(required, checks).judge(claim)` | the `Verdict`; only it can build one, an empty suite never passes |
| `DoneDoor(gate, write_done).finish(claim)` | calls `write_done` on a passed verdict only |

## The command

Each gate and standalone test run samples its whole process tree's resident memory every 0.2 seconds and cancels through the
existing stop path above the smaller of half of physical RAM and nine tenths of the smallest cgroup v2 `memory.max` at the
process's group or any visible ancestor. The cgroup enforces its own cap; the guard leaves a margin to report a clear stop
before that cap. Nested runs share the outer monitor. A
memory stop reports held bytes, the limit and the largest processes, exits nonzero and withholds passes and selective test
retries; machine history records `peak_tree_rss_bytes` and `memory_limit_bytes`. Without a process table it warns once and
continues. Starting peer pools also reserve RAM for ten seconds before new pools size themselves. Summed resident memory
counts shared pages more than once. This sampled RSS guard
cannot account for reparented children, unmapped tmpfs files, kernel memory or allocations between samples; it is not a
kernel-enforced machine memory guarantee.

Automatic test pools fit the available CPU budget, RAM, test count and worker cap. On Linux RAM is `MemAvailable` from
`/proc/meminfo`, bounded by cgroup v2 memory headroom at the process's group and every visible ancestor. Headroom counts
`inactive_file` cache as reclaimable; unlimited groups impose no bound. Missing or unreadable cgroup data leaves the other
bounds in place; missing `MemAvailable` falls back to available pages from `sysconf`. macOS keeps the `vm_stat` free,
inactive and speculative pages calculation. The pool line reports this budget as `available RAM`.

Sized test pools measure busy affinity CPUs from two `/proc/stat` samples 0.5 seconds apart, treating idle and iowait as
free. A shared three-second cache avoids repeated sampling. Without readable counters (including macOS), sizing uses the
one-minute load average and reports the fallback. Each pool reserves its workers in `pool-claims/` beside the gate leases:
claim reading, sizing and writing share one file lock. Each claim file stays exclusively locked for its pool's lifetime.
The OS releases that lock on crash or kill; unlocked files count for nothing and are removed by the next sizer. PID values
are diagnostic only, so PID namespaces and PID reuse cannot keep a dead reservation alive.
The CPU budget is `cores - ceil(max(busy + starting claims, all live claims))`, with a floor of one worker.
A peer test lease adds a fair-share ceiling. RAM, test-count and worker caps still apply. Nested runners
inherit the parent's claim and ceiling rather than reserving twice. Claim failures report once and retain the old load/fair-share
sizing. Claims younger than ten seconds are starting claims: three seconds cover the measurement cache, with seven seconds
of margin for worker startup. Adding them to busy cores deliberately favors a smaller pool while startup is uncertain;
after ten seconds the usual maximum avoids double counting. Pool notices and history include `source` (`measured` or `load`),
`busy` cores, `claimed` workers and `starting` workers.

Coordination locks never block: a busy lock reports load-based fallback. Cleanup closes the claim even if the coordination
lock is busy, leaving an unlocked file for the next sizer to remove.

Reservations are advisory: the floor, explicit pytest worker arguments, older runners, other CPU users, cache staleness and
concurrent nested work can still oversubscribe cores. Worker startup beyond ten seconds can again overlap unrelated busy work.

```bash
python -m gate_runner_python plan --plan | python -m gate_runner test --receipts .git/gate-receipts.json -- python -m gate_runner_python run
```

The plan is `unit<TAB>key` per line on stdin (empty key: never skipped). A unit whose key has a receipt is skipped; the rest are appended to
the runner command (after `--`: any command that takes the units last and exits 0 when they are green) and run under a lease (`--slots`,
default 1, so gates started at once queue and say who holds the slot) and under `--wall` and `--idle` limits that stop the runner's whole
process tree. Each unit is recorded when the runner exits 0, unless it reports nonjudgment by writing a reason to
`$GATE_RUNNER_UNJUDGED`. Nonjudgment withholds every suite pass from that invocation, even explicitly reported passes,
and propagates to step receipts and the whole-gate receipt used by pre-push. The gate log records an incomplete verdict.
Matching older suite, step and gate pass keys are discarded, so restarting cannot revive the evidence withheld by that run.
Exit 0: green, not judged, or nothing to run; 1: the runner failed or was stopped; 2: usage.
The core knows no language: the Python adapter's runner is `python -m gate_runner_python run` (pytest in parallel, serial and quarantine
stages); a .NET one would wrap `dotnet test`.

### The gate's steps at once

```bash
python -m gate_runner steps --runner just guard lint typecheck test      # each name is a recipe the runner is asked to run
```

Runs every step at once, each into its own log, and prints little (an agent reads it, tokens are the cost): green is one line,
`gate ok: 13 steps (2 skipped), 142s`; red is per failed step `FAIL lint (exit 1) 2s | log PATH` (plus its pytest `FAILED ...` ids) and
`gate FAIL: lint (1 of 13 steps), 142s` (exit 1). A gate queued for the machine-wide slot says so once, then every 5 minutes, naming the
holder, and `gate: got the gate slot after Ns` when it gets it. `GATE_VERBOSE=1` brings back the long form: header, one line per step as it
starts and ends, heartbeats, the head and tail of each failed log, one line per step at the end, the budget warning. `GATE_STEP_BUDGET` (default 60) and `GATE_BUDGET` are seconds (without it the gate budget is measured: the p90 of the last 20 runs of the same steps plus 25%, silent without 5 such runs). A step reaches the terminal while its output
goes to its log through the descriptor in `GATE_NOTICE_FD` (a test slot's "waiting" line uses it). Because each name stays a recipe in the
justfile, the gate graph still reads its edges.

Pass `--test-step test --static-step lint --static-step typecheck` to cancel tests on lint/type failures while keeping green runs
parallel. The cancelled step says `not run` and names the failed checks. Repeat either option for multiple steps.
Runners may write completed suite names to `$GATE_RUNNER_PASSED` and a JSON map of suite names to failing IDs to
`$GATE_RUNNER_FAILURES`. A later pass with the same key reports the suite and its prior failures as a flake.

### Changed files for per-file linters

```bash
python -m gate_runner changed --config pyproject.toml --config ruff.toml 'python/*.py' 'python/tests/*.py' | xargs -0 ruff check
```

Prints, NUL-separated, the files that differ from the upstream merge-base (committed, staged, unstaged, untracked and not ignored; a deleted
file never counts) and match a glob. Everything matching is printed instead on `--scope all`, when a `--config` file changed, or with no base
(not a repo, no upstream): run too much rather than too little. `--not GLOB` drops a match. `gate_runner.changed.select(...)` is the same in Python.

### The gate's tree record

```bash
python -m gate_runner start                                              # first step of the gate: note the working tree
python -m gate_runner passed --gate check                                # last step: record it, if no file changed during the run
python -m gate_runner pre-push --gate check -- uv run just check         # the hook: skip the gate on a tree that passed it
```

The tree is what `git add -A` would commit; the key adds the upstream merge-base. `pre-push` skips only when the tree is clean, HEAD is what
is pushed (`PRE_COMMIT_TO_REF`) and the key is recorded; anything else runs the command in place of the process. The record is a receipt named
`gate-<gate>` in the same file, so every worktree of a checkout shares it. `GateState(repo, receipts, env)` is the same in Python.

A failure is never recorded. A missing or damaged file remembers nothing and is repaired by the next `record`. Two writers at once
may lose one record (the file is replaced whole, atomically): the cost is one rerun, never a false pass.

## The run summary

`steps` writes `summary.json` (run folder, and the newest one in the log root). `schema` 2 adds what a CI job or a factory needs to
judge a run without parsing logs:

| field | meaning |
|---|---|
| `commit`, `tree`, `dirty` | the commit and the working tree the verdict is about (empty outside git; `dirty` is null when no `start` noted the tree, then `tree` is HEAD's) |
| `verdict` | `pass` only when something was expected and every expected step passed or was reused; else `fail`, `incomplete`, or `running` |
| `expected`, `executed`, `reused`, `missing` | step ids: planned; ran; skipped on a receipt; neither passed nor reused |
| `steps.<id>.outcome` | `pass`, `fail`, `skipped`, `reused`, `unknown` |
| `steps.<id>.began`, `ran`, `ended`, `wait` | schema 3: epoch seconds it was queued in the check, started running, ended; seconds it waited for a heavy slot (`ran` missing and `ended` missing = waiting) |
| `state`, `queue` | schema 3: `queued` while the check waits for the gate slot, with `queue` = `{state, for, since, holder: {who, pid, since}}`; null once it runs |
| `label`, `gate_wait_seconds` | schema 3: `$GATE_LABEL` (the caller's name for this check: subtask, feature-merge, release) and the seconds spent in the gate queue |

Skipped checks are never a pass: a run where every expected step was skipped is `incomplete`. `status` and `state` keep their
schema-1 words (`FAIL` in capitals); filter on `outcome` or `verdict`. Readers ignore keys they do not know; no `schema` means 1.

## Reading a run as a trace

`gate_runner.trace` reads a summary as data from a place that may be untrusted (a slot's folder): at most 1 MiB, never a link, every
field typed, text clamped and stripped of control characters, at most 200 steps. `read(folder, history_rows)` gives a `Trace`:
steps with `state` (`pending`, `waiting`, `running`, `pass`, `fail`, `skipped`, `reused`, `stopped`), `lane` (parallel steps get their own),
`usual` (median of the last 20 passes in `history.jsonl`, none under three passes) and `slow` (at least twice usual and five seconds over);
`last` names the step that ended last and `held_up` those that waited five seconds or more. `log_tail(folder, step)` reads at most 4 KiB from
a log inside the folder; `stats(rows)` gives each step's mean, 90th percentile, failure rate and last durations.
