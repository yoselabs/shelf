<!-- rendered by `blueprint gate render` sha256=ae673d03c325aaf3: never edit -->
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

| the behaviour is | the test is | it goes in |
|---|---|---|
| something an actor does or sees | a scenario | `packages/<name>/tests/features/` |
| one function's logic or a single-call rule | a unit test, table-style | `packages/<name>/tests/`, mirroring the source path |
| a shelf package's own contract | that package's tests, in the shelf | never here; one wiring scenario here |
| an architecture rule | the architecture check ([architecture.md](architecture.md)) | `tests/` |

## Slow tests

A test costing seconds (a real build, a wheel, a browser) gets the `slow` marker. Per-commit pass: left out; a second pass
runs it only for a suite whose key changed since it last passed (editing the test or code it reaches; docs-only → none).
Release run: always.

| run | what runs | how |
|---|---|---|
| `just check` | every test but `slow`; plus the `slow` tests of each suite whose key changed since they last passed | `[tool.blueprint.test] marks = "not slow"` in `pyproject.toml` (never pytest's `addopts`: `check-all` would skip them too) |
| `just check-all` | every test, `slow` too, with the coverage floor | `test-all` ignores `marks` |
| only the slow ones | `just test-all -m slow` (floor off: a partial run can't meet a whole-repo floor) | arguments go to pytest |
| a name | `just test -k name`, `just test -m "not net"` | the later `-m` wins over the configured one |

`test` and `test-all` take pytest's arguments. A run with arguments is an override → writes **no receipts** (a later plain run
would skip a unit nobody ran in full).

## Don't

- Pin a test to private structure: a behaviour-neutral refactor must not break tests.
- Snapshot a whole transcript.
- Delete tests by count or coverage alone; only with proof (a mutation run) they guard nothing.
- Assert one rule at several layers.
- Weaken a test to pass → fix the code.

## Bug workflow

Failing scenario → see it red → fix → see it green → `just check`.
