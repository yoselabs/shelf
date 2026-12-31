# gate-runner — changelog (formerly any-gate)

AI-facing only: one line per contract-shape change, arrow notation.

## 0.25.0

- `summary.json` (schema 3) says when each step began, started running and ended (`began`, `ran`, `ended`, epoch seconds) and how long it waited for a heavy slot (`wait`); a check waiting for the gate slot now writes a summary too, state `queued`, with `queue` naming the holder; `label` (from `$GATE_LABEL`) and `gate_wait_seconds` are in it. History rows carry the same times, the label and the tree.
- `gate_runner.trace` reads a summary as untrusted data (size cap, no links, typed, strings clamped) into steps with state, lane, usual time and a slow flag; `log_tail` reads a failed step's log end inside the folder; `stats` gives per-step mean, p90 and failure rate over history.
- `hold(..., on_wait=...)` reports each wait with its holder; `run_steps(..., launched=...)` says when a step really started.
- The slowest 30 tests (was 20) are kept in `test.detail.json` and each pool decision records `asked` (workers wanted by test count, under the cap) beside `workers` (granted) and `limited_by`.

- Measure external CPU load across the whole isolated rerun using affinity CPU counter deltas minus child rusage, with injectable readings and strict judgment when measurement fails.
- Preserve every named CPU nonjudgment and its measured time and limit in compact and verbose gate summaries.

## 0.24.0

- Keep queue tickets alive with file locks across PID namespaces; remove abandoned waiters so free test and gate slots remain available, preserving legacy ticket liveness.

- `reserve_jobs` takes the machine's resources from an injectable probe, so a caller's tests do not depend on the free memory of the box.

- Add injectable quiet-machine sampling and a bounded wait using fresh CPU activity outside the measured process.
- Propagate nonjudgment through suite results, step and whole-gate evidence, and pre-push reuse without failing successful commands.
- Invalidate matching older pass keys when a run is not judged, preserving other inputs and genuine failure history.
- Refuse selective failure recording as well as passes for an unjudged incomplete run, while its non-zero exit refuses the gate.

- Retry an owning gate's parallel memory stop with every selected step running one at a time; retain the higher sampled peak and withhold passes if a step still exceeds the unchanged limit.
- Cap automatically planned test pools by the enforceable run memory limit as well as available RAM.
- Leave receipt storage untouched when invalidating a pass that was never recorded.

- Reserve RAM for starting peer pools before sizing workers, preserving the one-worker floor.
- Bound each gate or standalone test run's resident process tree to the smaller of half of physical RAM and nine tenths of the smallest cgroup v2 `memory.max`; cancel over-limit work as not judged, with one diagnostic and no pass or selective failure retry. Cgroups enforce their own cap; the guard leaves a margin for a clear stop. Summed resident memory counts shared pages more than once.
- Record peak sampled tree RSS and the memory limit in machine run history; nested runs share the outer monitor.

## 0.23.1

- A gate slot whose holder, and a queue ticket whose owner, was recorded from another pid namespace (a sandboxed gate) is no longer judged gone by its pid; tickets gain `ns` (needs process-lock 0.9.0).

## 0.23.0

- Send tag-only pushes with both local and remote refs under refs/tags/ to the tag checker. Skip deletions; gate every other
  nonbranch update, including refs/dolt/*, on HEAD, regardless of its object. Task pushes use Dolt's own bare cache repo,
  which has no hooks and never reaches this hook.
- Reuse commit-tree receipts from the repository's shared receipts file regardless of checkout dirt. Rerun always steps for
  receipted HEAD pushes; refuse non-HEAD branch commits unless already passed and no always steps exist.
- Require a clean checkout only for unjudged HEAD commits. Refuse unjudged non-HEAD commits with exact worktree, check and push
  commands; dirty refusals name paths and quote commit and move commands without suggesting stash or discarding work.
- Blueprint's existing gate-runner hook inherits the change on upgrade; everyday just check gains no work.

- The number of test workers (`PYTEST_XDIST_AUTO_NUM_WORKERS`, `-n` in `PYTEST_ADDOPTS`) no longer expires a saved pass, so a push after a green check reuses it whether or not the variable is set on both.

## 0.22.0

- Machine run records include every `test_pools` sizing decision, with workers, estimated tests, cores, sampled load, nullable fair share, sizing bounds and limiting term; `GATE_STEP` attributes child decisions to their step. Pool evidence failures report a diagnostic and preserve the verdict.

- Test-slot metrics accumulate all acquisitions and test steps under a lock instead of overwriting earlier waits; inherited slots add no wait. Run history retains per-step waits so queue estimates subtract total waiting from the matching test-step durations.

- Sized test pools use cached affinity-only `/proc/stat` busy cores and locked live worker claims beside gate leases; peer fair share is an additional ceiling. Claims release on completion or failure and nested runners reuse the parent reservation. Unavailable measurement or claims report a load-based fallback; pool notices and history add source, busy, claimed and starting.
- `pool_claims.reserve_jobs(count, env, say)` sizes non-pytest work with the same CPU activity, RAM and live claims as tests. A saturated machine leaves one worker.
- Pool claims use lifetime file locks rather than PID liveness, so crashed pools lose their reservations. Claims younger than ten seconds are added to busy cores before taking the maximum with all claims.
- Pool coordination locks never wait; contention reports the fallback.

- Gate steps size CPU pools from one fresh activity sample taken before sibling steps launch; nested gates preserve the outer sample and live pool claims still share the CPU budget. Failed start sampling leaves pools measuring live; invalid inherited samples retain the warning and load-based fallback.
- One busy moment no longer leaves a large pool with a single worker: it keeps a quarter of the cores (8 cores or more), never more than the cores other pools have not claimed.

## 0.21.0

- Optional open/read instrumentation reports malformed rows, undecodable paths or commands and failed log writes with their cause; missing instrumentation remains quiet and check verdicts stay unchanged.

- Lost history, malformed history/detail JSON, unavailable log roots and failed summary or machine-history writes report their path and cause; optional diagnostic failures preserve the check's verdict. Concurrent summary writers use separate temporary files.

- Linux pool RAM: free pages → `MemAvailable`, bounded by cgroup v2 ancestor headroom including reclaimable inactive file cache; missing data falls back to sysconf or other readable bounds. Pool notice says `available RAM`; macOS sizing, CPU caps and concurrent-run fair sharing unchanged.

## 0.20.0

- `GATE_TEST_PRIORITY=1` also gives whole-gate waiters priority for the next free `gate` lease across repos and processes; running holders, stale-holder give-up behavior and explicit wait limits stay unchanged. Killed priority waiters are ignored. Older consumer pins ignore the gate queue and may win the lease race until upgraded.

- `GATE_TEST_PRIORITY=1` test waiters take the next free slot before ordinary, aged or background waiters, without interrupting holders; priority overrides the background slot restriction. Dead waiters are ignored. All contenders must use a priority-aware runner for guaranteed ordering: older queue readers ignore priority, and runners without the queue race for the same leases. An unusable queue retains the ordinary lease fallback without priority guarantees.

## 0.19.0

- Remove `test-series` and its multi-pass parser: blueprint's removed slow pass was its only repository caller. Ordinary `test` keeps lazy slot acquisition and suite receipts. Upgrade blueprint alongside gate-runner and remove custom callers of this command.

- All CLI entries and direct step launches remove inherited Git repository location variables before starting children; `GIT_CONFIG_*` stays intact so caller configuration and isolation overrides still apply.

- `Resources.fair_share` overrides the load budget; test runners inherit the owning test-slot PID and resolved slot count for peer-aware sizing.
- Use the repo CPU limit for every test scenario, removing marker-specific ceilings.

- Step launches drop inherited `PYTHONPATH` before adding the gate's own optional instrumentation path.

## 0.17.0

- Give each steps invocation an isolated temporary plan cache shared by its child steps.

- `steps --static-step NAME --test-step NAME` cancels tests after lint/type failures and names the cause. Suite receipts remember failing IDs and report a later pass on identical inputs as a flake. A stopped runner (wall, idle, stall) now records the suites it explicitly wrote as completed to `$GATE_RUNNER_PASSED`, never the rest.

## 0.16.0

- Auto worker planning budgets `max(cores // 4 (at least 2), cores - ceil(one-minute load))` cores, still bounded by RAM, test count and the cap; the pool notice reports cores and load. Explicit worker counts remain the caller's choice.
- additive ⇒ `test --stall S`, `run_runner(stall=300)`: stop silent trees without CPU progress, 0 disables; stopped runs record no passes and release their slot; `REPEAT_WAIT_NOTICE` 300 -> 120, so a run waiting on a lease is never silent as long as the stall window.

- Production slot coordination modules are `slot_queue` and `slot_session`, with `SlotSession` and `RunArguments`; background runs retain every original hang limit.
- `test-series` reads JSON `{argv, plan}` passes, retaining one lazily acquired test slot across them; each pass keeps its own receipts. Test waiters run short-first from plan size and machine history, become FIFO after 300 s, ignore dead waiters and fall back to ordinary leases if the queue is unusable. `$GATE_BACKGROUND=1` queues behind interactive work until aged, uses at most `test slots - 1` slots (one on a single-slot box), and retains the original runner and step hang limits.
- Background gates also leave one outer gate slot free where there are two or more, so interactive runs can reach the reserved test slot.

## 0.15.0

- additive ⇒ per-box `gate-runner/runs.jsonl` beside the lease cache (`XDG_CACHE_HOME`, override `GATE_RUN_HISTORY`): one bounded, best-effort append per gate with commit, verdict, step and slot timings, load, suite counts and slow-test detail; rotate at 4 MiB, keeping one archive.
- `test --slots` defaults to `$GATE_TEST_SLOTS`, else 1 with `mdatp` on PATH, else `min(2, max(1, CPUs // 6))`; `OwnLimit` leaves `tests.limit` untouched beside older runners; the runner inherits the test slot's lease root.
- additive  ⇒  `summary.json` schema 2 (`gate_runner.summary`): new top-level `schema` (2), `commit` (HEAD), `tree` (the working tree judged, as `start` noted it; HEAD's tree when nothing was noted; `dirty` true/false against HEAD's tree, null when the working tree was not examined), `verdict` (`running` | `pass` | `fail` | `incomplete`), `expected` (every planned step id), `executed` (ran: pass or fail), `reused` (skipped on a receipt), `missing` (expected, neither passed nor reused); per step `outcome` (`pass` | `fail` | `skipped` | `reused` | `unknown`). A run where every expected step was skipped, or none was expected, is `incomplete`, never `pass`; `steps` exits 1 when it would have exited 0 but a step was skipped without a receipt. Compat: `status` is unchanged (`pass`, `FAIL` in capitals, `stop`, `skipped`, `pending`, `running`), as are `state` and every older field; a reader filtering lowercase `fail` should read `outcome`/`verdict`; `history` also counts a lowercase `fail` row. Readers ignore unknown keys; absent `schema` means schema 1.
- `test --idle` default 600 -> 1500, above the adapter's stage limit and a 900 s test timeout.
- additive  ⇒  `capped --max-rss-mb N -- CMD...` runs CMD and stops its process tree over N MB resident (stream-proc `max_rss`; exit 1 over the cap, 2 with no process table); needs stream-proc with `max_rss`.
- 0.14.2: `changed.everything`'s non-git fallback also skips `.claude`.
- 0.14.1: measured subprocess integration scenarios carry explicit slow-test budgets; runtime behavior unchanged.

- Green record after a queue (ogy-3o42m): `steps` notes the tree again once it holds its gate slot (new `GateState.holding()`, only when `start` noted one); `start` ran before the wait, so any edit during a queued gate voided its pass and the push hook ran the gate again; additive, no signature changed.
- Independent done-gate (tl move): new `gate_runner.done` (`Outcome`, `CheckResult`, `Check`, `Command`, `run_suite`, `Claim`, `Verdict`, `DoneGate`, `DoneDoor`); additive, nothing removed. A `Verdict` is built only by `DoneGate.judge`; `done` is written only through `DoneDoor.finish`.
- Gate slots beside older gates (shelf-j0sl.1): `hold()` takes `any_lease.OwnLimit(slots)` and never reads or writes `<root>/gate.limit` (gates on older code declare 1 there and raise on any other number); the mismatch fallback line is gone; needs any-lease 0.5 (`OwnLimit`), dependency floor `any-lease>=0.5,<1`
- Gate slots by box (shelf-zmdm): `--gate-slots` default `1`  ⇒  `default_gate_slots(env)`: `$GATE_SLOTS`, else `2` where Defender's `mdatp` is on `PATH`, else `5`; `hold()` asked for a number other than `<root>/gate.limit` raised `ValueError`  ⇒  runs under the declared number and says so once
- Gate holder named by its agent session (shelf-ulio): `hold(..., holder=)` and `heavy_slot(..., holder=)` write `meta={"holder": ...}` into the lease record; `wait_message` prints it before the label, `tick_message(waited, label, session="")` prints it instead of the repo and branch; new `gate_holder(env, *, home, user, host, cwd) -> str` (`$GATE_HOLDER`, else `any_agent_session.current(...).label()`); new dependency `any-agent-session>=0.1,<1`; a record an older gate wrote reads as before
- `plan.RAM_PER_WORKER_GB` 2.0 -> 0.5 (shelf-nj4y): the pool is sized by free RAM / 0.5 GB, not / 2.0; same signatures. Measured: heaviest suite peaks 0.21 GB a process; a busy box got 3 workers (576 s) where 5 took 285 s.
- Renamed from `any-gate` (2026-12-01, ADR 0008 tool-naming rule): package `gate-runner`, module `gate_runner` (`python -m gate_runner`), config table `[tool.gate-runner.python]`, env vars `GATE_RUNNER_*` (was `ANY_GATE_*`). Entries below name the old module `any_gate`; old `any-gate-v*` tags stay. First release under the new name must cut `gate-runner-v0.11.0` or later.
- Run record (shelf-wofp, shelf-kpwe, shelf-sr4a, shelf-jeu3): `summary.json` gains `load_start`, `load_end`, `load_max` (`load.LoadWatch`) and a step's `detail` (read from `$GATE_DETAIL_DIR/<step>.detail.json`, which the gate sets to the run folder; any-gate-python's test step writes `top5`, `slowest`, `packages`); `<log root>/history.jsonl` keeps a line per step per run plus one `<run>` line (`history.append/read/top_steps/trend`, verb `any-gate history [--top N] [--step S]`); `--gate-budget`/`$GATE_BUDGET` default is gone: unset, the budget is `budget.measured` (p90 of the last 20 green runs of the same steps +25%, none under 5 runs, so silent); the budget warning prints the load.
- A red gate's closing lines (after `gate FAIL ...`): per failed step `NAME log: PATH` (this run's log) and its pytest `FAILED ...` short-summary lines (first `steps.FAILED_IDS`, 20); `render` output only, green unchanged (shelf-8kfl).
- `pre-push` on a green tree still runs the steps whose `[wide]` reason starts `change-set` or `outside-files` (`inputs.always_steps`, `--runner` default `just`): commit a secret, then its removal, and the push is no longer waved through (shelf-duib).
- Declaration file moved (ADR 0035): `inputs.FILE` is `.config/gate-inputs.toml`; `inputs.ROOT_FILE` (`gate-inputs.toml`) is read only when it is absent; `inputs.own_file(repo)` names the one read; both count as gate definition.
- Pool record (shelf-r3xj): `plan.limiter(tests, resources)` returns the line a run prints for its pool: size, each term (cpus, ram, tests, cap), free RAM, the term that set the size; any-gate-python stages print it when it sizes the pool itself.
- Heavy steps (shelf-l2dg): the `[heavy]` table of `gate-inputs.toml` / `.blueprint/step-inputs.toml` (`step = "why"`; `inputs.heavy`) names steps that wait for one of `--heavy-slots` (`$GATE_HEAVY_SLOTS`, default 2, 0: off) units of the `heavy` lease before they start, across gates; light steps run free. `gate_lease.heavy_slot`, `HEAVY_LEASE`, `HEAVY_ENV` (a gate started by a heavy step takes no second slot); `run_steps(heavy=, slot=)`; a stop while queued reports the step "not judged" (`errors.Cancelled`).

## 0.10.0

- Lease (shelf-tw89): the override line for a holder past `STALE_AFTER` names it: `its holder (pid N) is stale, M min old`. Waiting notice (pid, age, kill hint), `--wait 0` exit 75 and the override were already in. Not done: a no-CPU stale test (age alone judges).
- Gate visibility (shelf-uwjl, shelf-vku1, shelf-2ncw, shelf-pks1). `steps` prints on stderr, in this order: line 1 `gate: run <id> logs <folder>`, then per step `gate NAME: running | skipped (why) | pass Ns | FAIL (exit N) Ns`, and `gate NAME: still running Ns, last output Ns ago | log PATH` for a step silent `--heartbeat`/`$GATE_HEARTBEAT` seconds (default 30; 0 off); the old header, per-step lines and footer follow unchanged. The `skipped NAME: why` line scanned by other tools is unchanged (the live skip line is `gate NAME: skipped (why)`). `run_steps(logs=, progress=, heartbeat=, started=, ended=, labels=)`, `run_and_report(logs=, heartbeat=, started=, ended=)`; `steps.HEARTBEAT`, `steps.INFRASTRUCTURE`.
- Logs: `<this worktree's git dir>/gate-logs/<run id>/<step>.log` (was `<shared git dir>/gate-logs/<step>.log`, overwritten per name), written as the step runs (flushed per line), every step's, last 10 runs kept; `$GATE_LOG_ROOT` overrides the root. An unwritable root falls back to `$TMPDIR/any-gate-logs/<hash>/`, then to no kept logs (said in line 1; a failed step's log is still printed). New `any_gate.runlog` (`open_run`, `RunLog`): `summary.json` in the run folder and, as the worktree's latest, in the root: run, state (`running` | `ok` | `FAIL (exit N)` | `busy` | `interrupted`), per step status/why/seconds/log/rerun, load average, the rerun command; rewritten on every step end, so a poller sees progress. `state.worktree_path`, `state.branch`.
- `steps --plan`: prints `run NAME: why` / `skipped NAME: receipt H` for the current changes to stdout and runs, queues and records nothing.
- Lease: `steps --wait SECONDS` (`gate_lease.hold(wait_total=)`): `--wait 0` fails at once with exit 75 (`gate_lease.BUSY`, `LeaseBusyError`) naming the holder. The lease label is `gate in <repo> (branch B, bead X): <steps>` (`--bead`/`$GATE_BEAD`; `hold(same=)` keeps "a gate already runs in this repo" working: a holder label equal to or starting with `<same> ` is this repo's). Exit codes of `steps`: 0 pass, 1 a check failed, 2 usage, 70 the gate itself failed (every failure an internal error), 75 busy; listed in `steps --help`.
- Not done: cpu in the heartbeat line; a "waiting for lock" line from blueprint's `ui-install` (the lock now fails at its limit naming the holder, blueprint 0.20.0).

## 0.9.0

- Per-step green receipts (shelf-pv71): a step is skipped only when a receipt says it passed on its CURRENT inputs, never merely because nothing changed since the upstream merge-base. After a step passes, `steps` records `step-<name>` = `key(step, blob ids of the files its globs match, blob ids of the gate definition: justfile, .blueprint/*, gate-inputs.toml)` in `gate-receipts.json`; blob ids come from `state.working_files(repo, env)` (temp index, `ls-files -s`: no file opened). A step whose inputs never passed (fresh clone, ungated base) runs. Skip line is `skipped NAME: receipt <8 hex>`; run reason `run NAME: no receipt for <8 hex>` (the `N changed (GLOBS)`, `no gate passed this tree`, `gate definition changed`, `changed files unknown` reasons are gone). `--all` ignores receipts but records its passes. Nothing recorded for a failed/stopped/skipped step, one that noted `0 ...`, any step when `gate-unjudged` is set, or a step whose inputs changed during the run. `inputs.explain/unaffected(repo, names, receipts, files)` (new args, `recorded` removed); new `inputs.files_of`, `step_keys`, `receipt_name`, `steps.recordable`, `run_and_report(finished=)`.
- `Receipts.record` takes an exclusive `flock` on `<file>.lock` around read-modify-write: gates recording at once lose no record (was: "may lose one").
- `steps --label STEP=LABEL` (repeatable; `run_and_report(..., labels=)`, `render(..., labels=)`, `header(..., labels)`, `failure_lines(step, labels)`) prints LABEL (`backend:lint`) wherever the gate names STEP: header, status line, failure head, `skipped` line (`skipped LABEL: why`), `not judged` and footer; recipes, logs and `gate-logs/<step>.log` keep the step's name. `steps --invoked-from DIR` with labels `project:step`: from inside a project folder only that project's steps run (`any_gate.scope.scope_steps`), the gate says so and notes `GateState.unjudged` so no pass is recorded; from the root, an unmatched folder or without labels nothing changes.

- Soundness check of step inputs: `any_gate steps --reads` (use with `--all`) judges each step's declared globs against the files its Python processes read, new module `any_gate.reads` (`judge`, `opaque_commands`, `audit`, `lines`; `Trace`, `Verdict`). Statuses `UNDER` (proven read outside the globs; exit 1), `SOUND`, `CANNOT` (an opaque command ran: any non-Python program, `python -I/-E/-S`, `uv`, shells; never a green), `WHOLE` (`*`), `ALWAYS` (no declaration). Over-wide globs are one `wide` line, information only. The audit hook (`opens`) also writes `<step>.reads` (reads, listed folders, spawned programs) when `GATE_READS_ROOT` is set; `opens.env_for` sets `GATE_READS_LOG`; the import system's folder listings are not counted. `run_and_report(hook=)`; `inputs.DEFINITION` is now public.
- `any_gate.notice` (`announce`, `descriptor`, `scrub`): `steps` announces `GATE_NOTICE_FD` (still a bare number, shell recipes write to it) with `GATE_NOTICE_ID` = `dev:ino`; the receiver (`cli.notice`) writes only while `fstat` of the number matches, else stderr; `test` strips both from its runner's tree. Spawn sites that inherit the pair: step children (intended), anything below them (harmless: a reused or closed number fails the check).

## 0.8.0

- `any_gate test` strips `GATE_NOTICE_FD` from its runner's environment (`run_runner(..., env=)`): the number is a descriptor of the gate's own process, and in the runner's tree it named an xdist worker's pipe to its controller; a notice written there stalled the run until the idle limit (600 s).
- A gate that judged nothing records no green: `any_gate unjudged --reason R` (`GateState.unjudged`, `unjudged_reason`, marker `gate-unjudged` in the git dir, `state.UNJUDGED`) makes `passed` record nothing and say why; `start` clears it. `any_gate test` with an empty plan marks it (0 suites planned although the gate said run). A step that passes on the network's word (offline `dep-audit`, `tag-check` on local tags) marks it too.
- `steps` takes the gate lease first, then decides what to skip (`_decide`): files edited during the queue are seen.
- `state.working_tree(repo, env)` = the temp-index tree id `working_key` is built from (`working_key` unchanged).
- Gate output, log-driven and terse (`steps.render`, `steps.header`, `any_gate.note`): header `gate base=<sha7|NONE> files=N|all: <steps>`; no pre-run `run X:` lines; after the steps one line per step, `ok|WARN|FAIL|stop NAME Ns [⚠ over Bs] | <why it ran> | <step note> [| log PATH]`, a skipped step as its `skipped NAME: why` line (prefix contract kept), footer `gate ok|FAIL a b | 4 ok 1 skipped | 41s` (replaces `gate: a 3s · b 5s -- total` and `gate: failed:`). `note(text)` prints `gate-note: text` into the step's log; the last one is shown; a note starting `0 ` on a step the gate said to run is WARN. A failure shows its first 10 and last 10 log lines (each cut at 200 chars) and `log: <git-dir>/gate-logs/<step>.log` (kept, overwritten per run; `Step.log_path`). `FAILED_LOG_LINES` is now 20. The header asks git again (base + change set: 4 calls) because `inputs.explain` does not hand its change set on.

- Gate lease (review fixes): `hold` waits for a live, fresh holder instead of running anyway at `--gate-wait`/`$GATE_WAIT` (now the re-judging interval, 900 s); it runs anyway only when the holder's pid is gone, unnamed, or older than `$GATE_STALE_AFTER` (7200 s), and says which. `ANY_GATE_LEASED` holds the owning gate's pid and waives the lease only while that pid lives (a daemon a step started no longer waives later gates; a bare `1` waives nothing). The first wait line is also written to `/dev/tty` when stderr is captured (a git hook) and says `a gate already runs in this repo` when the holder is this repo's. Lease root: `gate_lease.default_root(env)` = `$GATE_LEASE_ROOT`, `$XDG_CACHE_HOME/gate-leases`, else the account's home from the password database (not `$HOME`); an unusable root warns and runs without a slot.

- `any_gate steps` holds one machine-wide gate slot (`gate_lease.hold`, lease `gate`, `--gate-slots`/`$GATE_SLOTS` default 1, 0 = off): a second gate prints one `gate: waiting for a gate slot, held by ... (pid N, held M min)` line (repeated every 5 min) and waits, at most `--gate-wait`/`$GATE_WAIT` 900 s, then runs anyway and says so. Steps inherit `ANY_GATE_LEASED=1` so a gate inside a gate never waits on its parent. `wait_message(wait, what=)` and `REPEAT_WAIT_NOTICE` moved to `any_gate.gate_lease` (still importable from `any_gate.cli`). (shelf-7aqn)
- Gate output says why (log-driven): `inputs.explain(repo, names, recorded) -> (skips, runs)`; `steps` prints `run NAME: N changed (GLOBS)` / `run NAME: no gate passed this tree | gate definition changed | changed files unknown | declares no inputs | --all` before the steps, and `skipped NAME: none of GLOBS changed` after; `run_and_report(..., why=)`. `any_gate test` ends with `test: ran N of M suite(s), K unchanged since they passed -- Ss`. `inputs.unaffected` unchanged in shape, its text now names the globs.

- 0.6.0: `inputs.declared(repo)` = `.blueprint/step-inputs.toml` (blueprint's defaults) widened by the repo's `gate-inputs.toml`; a `[narrow]` step takes the repo's list alone; a change to the defaults file runs every step; `inputs.DEFAULTS`.

- 0.5.0: SIGTERM/SIGHUP stop every step tree; `Step.stopped` replaces exit 125 as "stopped by the gate"; a crashed step thread is a failed step (70); `GATE_FAIL_FAST`; `inputs.unaffected(repo, names, recorded)` runs everything on an empty change set no gate passed; a step named twice is refused. Contract otherwise unchanged.
- 0.4.0: live failures, `--step-limit`, `--fail-fast`, rename hole closed.
- unreleased (in 0.4.0): the gate prints at most `FAILED_LOG_LINES` (60) lines of a failed step's log, then `... N more lines: `just <step>` prints them all`; the head names the failures.
- 0.3.0: child output read through `Captured.text` (stream-proc 0.13.0); requires `stream-proc>=0.13.0,<1`. Contract unchanged.
- 0.2.0: breaking: `GateState(repo, receipts, env)`, `working_key`, `head_key`, `common_dir` take the environment git runs in (`PRE_COMMIT_TO_REF` is read from it); `run_steps` and `run_and_report` take `env=`; the CLI passes `os.environ`. Git and `vm_stat` calls run through `stream_proc.capture` with a timeout (600s per git call). No receipt or key byte changes.
- unreleased (in 0.2.0): `GateState` computes the tree from a copy of the index that keeps its mtime (a copy stamped now hid a same-size edit made in the entry's own timestamp tick: the wrong tree was recorded, `green` said no).
- unreleased (in 0.2.0): `any-gate test` asks again which suites are left once it holds the slot, so a gate that queued skips what the holder passed meanwhile.
- 0.1.0: `any_gate.steps` (`run_steps(names, *, runner, cwd, terminal) -> Report`, `render`, `run_and_report`) and the verb `python -m any_gate steps [--runner just --step-budget --gate-budget] STEP...` (`GATE_STEP_BUDGET` 60, `GATE_BUDGET` 180, `GATE_NOTICE_FD` for notices); `any_gate.changed` (`base`, `everything`, `changed`, `select(repo, patterns, configs, *, skip, scope)`) and the verb `python -m any_gate changed [--repo --scope --config --not] GLOB...` (NUL-separated paths); `GateState(repo, receipts)` with `start()`, `passed(gate) -> bool`, `green(gate) -> bool` (key `<tree> <base>`, receipt `gate-<gate>`); verbs `python -m any_gate start|passed|pre-push [--repo --receipts --gate] [-- CMD]` (default receipts: `gate-receipts.json` in the git common dir); `python -m any_gate test --receipts FILE [--lease-root --slots --wall --idle --cwd] -- RUNNER...` reads plan lines `unit<TAB>key`, runs `RUNNER UNIT...` for the units without a receipt under a lease and limits, records them when it exits 0; `run_runner(runner, units, *, cwd, wall, idle, on_output) -> RunResult(returncode, stopped)` (the pytest stages are `any-gate-python`'s runner); `workers(tests, Resources, ...)`, `Resources`, `detect()`, `too_wide()`; `key(**parts) -> str` (32 hex, canonical JSON, order-free, refuses non-JSON); `Receipts(path, *, keep=50)` with `has(name, key) -> bool`, `record(name, key)`; file `{"version": 1, "receipts": {name: [keys, newest first]}}`.

- 0.1.1: the receipts file is re-read under the test slot; `nice` for the runner; a too-wide alarm. Contract unchanged.
- 0.4.0: additive  ⇒  `run_steps(..., step_limit=, halt=, on_done=)`, `run_and_report(..., step_limit=, halt=)`, `Report.not_judged`, `STEP_LIMIT=3600`, exit codes 124 (step over its limit, tree stopped) and 125 (stopped by `halt`, never a pass); `steps --step-limit S --fail-fast` (refused with `--all`); a failed step's log is shown the moment it ends, each step runs in its own session (`stream_proc.run`), Ctrl-C stops every tree; `changed.changed()` lists both paths of a move (`--no-renames`); needs stream-proc 0.18  ⇐  0.3.0 showed failures after every step ended, had no step limit, hid the old path of a rename
- 0.7.0: + `steps --opens` (`run_steps(..., opens=Path)`, `run_and_report(..., count_opens=True)`, `any_gate.opens`: `prepare`, `env_for`, `collect`, `lines`, `Opens(step, opens, spawns, pythons)`)  ⇒  after the timing line, per step the Python file opens, process starts and Python processes; opens by non-Python programs and `python -I` are not counted; nothing else changed
