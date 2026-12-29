<!-- rendered by `blueprint gate render` sha256=14296b825bd7e308: never edit -->
# Testing

Stack-neutral. The stack file names the tools.

## Principles

- **Planner states the acceptance as scenarios; writer implements them.** Scenario text (Given/When/Then, tagged by layer)
  comes with the bead; the writer writes the step code, then the feature code. A writer who invents the tests invents "done".
- **Scenario first, at the public surface.** The behaviour as an actor states it (a user task, a request, a command), run
  through the real surface, in process.
- **Test at the highest level that can observe the behaviour.**
- **Few unit tests**: only one function's own rule (a parser edge, a refused value, a table of shapes), written as tables
  from the start.
- **Extend, don't add.** Add to the goal's scenario file or the module's test file; a new file needs a new goal or module.
  Never name a file after a bead, fix or change.
- **A bug's regression test is a scenario** in its goal, covering every sibling path that takes the broken input, tagged
  with the bead id.
- **Hermetic.** No real network, clock, home directory, git config, env var, model or OS service. Clear what the shell
  leaks, a git hook's `GIT_DIR` and `GIT_INDEX_FILE` included (else a test's `git -C <tmp>` writes the real repo). Fake at
  the process boundary, not past the code under test.
- **Parallel-safe.** Each test owns its temp directory, port 0, its own state; none needs another to run first. An address
  where nothing answers is held for the test (a bound socket that never listens), never probed and freed (a parallel test
  takes the freed port).
- **No retries, no `sleep` for sync.** Flaky → fix or delete; wait on a condition.
- **Real thing in a lane, not instead.** A costly real dependency (git, database, model) gets contract tests proving the fake
  matches it.
- **See a guard red before trusting it**: break the code, watch the test fail, restore.

## Where a test goes

- Actor-visible behaviour → scenario in `python/<name>/tests/features/`.
- One function's rule → table-style unit test in `python/<name>/tests/`, mirroring the source path.
- Architecture rule → `python/tests/` ([architecture.md](architecture.md)).
- A shelf package's own contract → that package's tests; here one wiring scenario.

## Slow tests

`slow` marker for seconds-long tests (real build, wheel, browser). `just check` skips them unless their suite's key changed;
`just check-all` runs all. Arguments to `just test` / `test-all` are an override → no receipts.

One CPU limit per repo, call phase including subprocesses. Over → rerun once, alone, after the session's workers stop.
Still over or failing → fail the run; no receipt. No marker overrides or warning mode. Wall-clock timeouts catch hangs.

## Don't

- Pin a test to private structure: a behaviour-neutral refactor must not break tests.
- Snapshot a whole transcript.
- Delete tests by count or coverage alone; only with proof (a mutation run) they guard nothing.
- Assert one rule at several layers.
- Weaken a test to pass → fix the code.

## Bug workflow

Failing scenario → see it red → fix → see it green → `just check`.
