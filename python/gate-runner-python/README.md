# gate-runner-python

Formerly `any-gate-python` (renamed 2026-12-01; old `any-gate-python-v*` tags stay).

The Python adapter of [gate-runner](../gate-runner/README.md): which package suites a change reaches in a uv workspace, and the key each suite passed under.

```bash
python -m gate_runner_python plan --plan | python -m gate_runner test -- python -m gate_runner_python run
python -m gate_runner_python plan --explain      # the pytest paths, with the changed files on stderr
python -m gate_runner_python plan --reach 50     # how many suites each of the last 50 commits reaches
```

A change selects the packages it touches and, through the graph (dependencies, optional dependencies, dependency groups), every package depending
on them. A path the graph cannot see, or a pytest plugin package, selects every package. The lock is read per package through `uv export`, so a
release that only edits `uv.lock` reaches the packages whose resolved set changed, not all of them. When uv or the base tree cannot answer, every
package is selected: never a silent pass.

`--plan` prints `path<TAB>key` per suite. A package suite's key is its fingerprint: its files, its dependencies' files and resolved sets, and the
root pytest and coverage settings. The repo's own tests carry no key and always run.

## Config

The repo's own paths are read from `[tool.gate-runner.python]` in the root `pyproject.toml` (see `rules.py`): `no-effect` paths no package test can
see, `repo-tests` (the whole-repo tests that always run), and `gated` tests that run only when an input they read changed. A path entry is a file,
or a directory with a trailing `/`. With no config every path outside `python/` selects every package.

`[tool.gate-runner.python.reads]` maps a root file (an fnmatch glob, `*` crosses `/`) to the packages whose tests read it: a change to it selects those
packages and their dependents, and each of them keys its passes on the file's content. An empty list says no suite reads it. A root path in neither
`no-effect` nor `reads` still selects every package. The map is a claim, held by `reads_audit.audit(repo)` (the shelf runs it as
`python/tools/scan_rules`, the arch-scans step): it fails when a package's tests name a mapped file (or a folder holding one) the package is not mapped for, when
the root conftest or a plugin it loads names one, or when a test finds the repo root through `parents[3]` and its package is mapped for no file. It is a
static scan: a path built at run time, a constant defined in another module, and `src` code the tests point at the real repo are not seen.

`[tool.gate-runner.python.repo-reads]` keys the repo's own tests (`repo-tests`): a test-file glob -> the path globs it reads (`*` applies to every test). A keyed test
runs when its own file or a path it reads changed; a test no key names runs on every change; `!path/*` names a path the test only skips. Whole-repo scans
list the folders they scan, so a docs-only or yaml-only change skips them. `reads_audit.audit_repo_tests` fails when a test is not keyed or names a
top-level path (a string constant, an import of a workspace package or `tools`) that no pattern of its key covers.

## The runner

`run [--workers auto|N] [--wall S] [--idle S] [--nice N] [--pytest-args "ARGS"] PATH...` is the runner `gate-runner test` calls: pytest in stages, parallel
(xdist, sized to the tests and the box), then `serial` alone, then `quarantine` (a failing quarantined test is reported, never blocks). A stage
selects its lane through a pytest plugin, not `-m`, so the repo's own `-m` default stays in force. A stage over the wall or idle limit has its
whole process tree stopped. The repo declares the `serial` and `quarantine` markers itself.

Pool sizing measures busy affinity CPUs over 0.5 seconds on Linux, with a three-second shared cache and a reported
load-average fallback on macOS or unreadable counters. Worker claims beside the test leases reserve cores before workers
start and stay locked for the pool's lifetime; nested runs reuse their parent's claim. A crash or kill releases the OS lock,
making the reservation immediately inactive; the next sizer removes the file. PID namespaces and PID reuse do not affect
claim liveness. Available cores subtract `ceil(max(busy + starting claims, all live claims))`, keeping a quarter of the cores other pools have not claimed (at least one worker)
and using peer fair share as an additional ceiling. Starting claims are younger than ten seconds: the three-second cache
plus seven seconds of worker startup margin. They are added to busy cores so unrelated work cannot hide reservations;
after the window, the maximum avoids double counting.
Release `grow_to` checks this same availability with its existing RAM requirement; test-count and cap terms stay unchanged.
The pool line and run-history decisions report `source`, `busy`, `claimed` and `starting`. Small selections still skip resource sampling
and claims, recording null resource evidence. Explicit pytest worker arguments still take precedence over the sized pool.
Claims are advisory: floors, uncoordinated CPU users, cached measurements, older runners and parallel nested tests can
oversubscribe cores, as can worker startup beyond ten seconds. An unusable claim directory reports the fallback and retains
the previous load/fair-share sizing.

The parent records its pool before launching pytest. Pytest children receive neither `GATE_DETAIL_DIR` nor `GATE_STEP`, so
runners launched inside tests cannot append pool decisions to the outer gate's history.

Set pytest's `test_budget_s` to the repo's single call-phase CPU limit (the shelf uses 10 seconds), including subprocesses.
An over-limit passing test reruns once at session end, after all xdist workers stop, in a subprocess without xdist workers.
Before the reruns, wait at most 30 seconds for a quiet machine, polling every two seconds. Measure each whole rerun using
`/proc/stat` busy CPU counter deltas over the available affinity CPUs, minus the rerun's own child CPU from rusage, divided
by elapsed wall time. More than half those cores busy means overloaded: half the capacity stays free as headroom. A load
spike in the middle counts even when both endpoints are quiet. The wait is bounded once per session, not once per test.
If the window is overloaded and the rerun fails only its CPU limit, name that test **not judged: machine overloaded** with
its measured CPU seconds and limit in the check summary. CPU over twice the limit fails however busy the machine is; the
failure says **over twice the limit**. Exactly twice the limit can still be not judged under overload.
Nonjudgment does not fail the run, but withholds suite receipts, coverage unit caches, release full-pass evidence,
step receipts and the whole-gate pass used by pre-push. The next run judges the suite again, without a failed-node shortcut.
A quiet rerun over the same limit still fails, with no multiplier. A finished assertion failure or error fails immediately,
without a rerun. An unfinished test (timeout, killed process or crashed worker) reruns alone once only when fresh activity
shows overload after the original process stops. If it completes and passes its assertions and limits, it passes normally;
if it completes and fails, it fails normally. If it remains unfinished with overload over the rerun window, the run exits
non-zero and names it **not judged, machine overloaded, run again**. It earns no pass of any kind and no failure entry for
selective retry, so a push or merge gate is refused without blaming the test. This also covers an isolated CPU rerun timing
out. On a quiet machine, an unfinished test remains an ordinary failure. Unavailable load measurements retain strict judgment.
Signal timeouts are identified by pytest-timeout's raising frame; worker crashes use xdist's crash-item hook. A stage killed
while a test is active uses its controller checkpoint to rerun the named active tests alone. Unstarted tests still block a
pass. A kill before a test starts, after its finish checkpoint, or of the outer runner itself cannot be attributed to a test
here and stays a run failure. Fresh CPU
counters currently require Linux `/proc/stat`; other systems report the unavailable probe and judge strictly. Historical
load averages include the rerun's subprocess tree, so they cannot safely replace fresh samples. Low free memory or occupied
swap alone does not establish current contention and is not an overload signal.
The load probe, pause, monotonic clock and rerun executor are injected for deterministic tests. `slow` never raises the limit;
`GATE_TEST_BUDGET` controls only Hypothesis deadlines: ordinary runs disable them, strict runs retain them.
Wall-clock stage and test timeouts catch hangs.

Selection shells out to `uv` and `git`; diagnostics use `any-printable`. The runner uses `gate-runner` (box sizing) and `stream-proc` (the limits).
