# gate-runner-python — changelog (formerly any-gate-python)

## 0.15.0

- Remove passed tests' temporary paths at teardown in every gate stage and isolated CPU rerun, including consumer gates without pytest configuration.
- Report failures on a nearly full temporary disk as machine problems through the unjudged channel, retaining a nonzero exit and withholding suite receipts and selective failure retries. Include the disk path and free inode/byte counts; synthetic ENOSPC on a healthy disk remains a test failure.

## 0.14.0

- `test.detail.json` keeps the slowest 30 tests (was 20).

- Judge isolated CPU overruns using load across the whole rerun; retain the bounded quiet wait, quiet-machine limit and unfinished-test handling.
- Fail CPU-only overruns above twice the limit even under overload, saying “over twice the limit”; report smaller overloaded overruns as not judged with their measured CPU time and limit, withholding all pass evidence.

## 0.13.0

- Accept pytest collection-only runs using pytest's resolved option, including `--collect-only` and `--co`, without awarding suite passes, receipts or selective retry state.
- Keep collection errors failing and unfinished test execution untrusted.

- Rerun CPU overruns after a bounded quiet-machine wait; report overloaded CPU-only reruns per test as not judged without failing them or awarding receipts.
- Distinguish completed CPU-only nonjudgment (exit zero) from unfinished overloaded tests (exit non-zero, “not judged, machine overloaded, run again”); neither earns any pass or selective failure retry entry.
- Rerun unfinished tests alone once only under observed overload, including timeouts and crashed workers; recover named active tests from a killed stage's checkpoint. Finished assertions fail immediately; quiet interruptions remain ordinary failures.
- Preserve strict limits, require completion of every selected test, and refuse recovery for unattributable cutoffs or recorded assertion failures.
- Recover a cut-off stage only when no outcome file was written, it was not stopped for memory, no collection error was recorded, and every selected test either finished or was active; a rerun that executed no passing call, or a run with tests that never started, stays failed.
- A stage that exits zero without completing every selected test is untrusted; tests rerun after a cut-off withhold the coverage data of a coverage unit.

## 0.12.0

- Keep test stage orchestration independent of the pytest plugin so consuming CLIs can start without pytest installed.

- Fail a suite with test files when pytest selects zero tests across all lanes, including deselection by addopts or collection hooks; report the suite and withhold its receipt.
- Preserve empty lanes, suites without test files, cached suites and fail-fast cut-offs. Duration markers remain inert and their tests still run.
- Explicit manual --pytest-args selection may match nothing without earning a suite receipt; managed receipt runs still reject emptied suites.

- Select package names through the full plan's selection logic without fingerprinting test suites or publishing an incomplete shared plan; retain completed-plan cache hits.

## 0.11.0

- Publish each pool decision through `GATE_DETAIL_DIR` for machine run history, including repeated units and runs without output callbacks. Small selections record one worker with null cores/load because they do not sample resources; pool sizing is unchanged and evidence write failures never fail tests.

- Sized pools reserve workers through gate-runner for their full lifetime, releasing on failure and passing the reservation to nested runners. Small selections remain unsampled; explicit pytest worker arguments keep precedence.
- Pytest launch environments drop `GATE_DETAIL_DIR` and `GATE_STEP` after the parent records its pool decision, so nested test runs no longer write into the outer gate's history.

- Package-root `changes/*.md` joins `CHANGELOG.md` as release notes: fragment-only changes select no package suite;
  Markdown under `src/` still selects the package and its dependents. Read auditing probes fragment paths separately from source paths.

## 0.10.0

- The staged runner accepts a test command so coverage units share its pool and lanes. The coverage worker plugin measures xdist workers using the project's existing coverage and subprocess settings without pytest-cov.

## 0.9.0

- Remove `--gate-runner-skip-long`, edited-file exceptions and long-deselection receipt bookkeeping. Every selected test runs regardless of duration labels. Register legacy `long` and `slow` markers as inert labels so strict-marker consumers keep collecting; the single configured CPU limit still applies. Upgrade blueprint alongside the runner and remove custom uses of the deleted flag.

- CLI planning/running and direct `run_tests` calls remove inherited Git location variables before starting pytest.
- Strip coverage startup variables from isolated CPU retries so coverage subprocess tracing cannot survive `--no-cov`.
- Start isolated CPU retries through the Python toolchain and retain long failure tracebacks even when the initial run suppresses them.

- Peer-held test slots replace the ordinary load budget with `cores // slots`; release pools retain their sizing rules under that ceiling. Pool notices name the share; unreadable lease folders warn and retain load sizing.
- Start isolated CPU retries through the Python toolchain and retain long failure tracebacks even when the initial run suppresses them.
- CPU retries disable coverage, preserve accumulated release data, and publish completed suites after a successful retry. Infrastructure errors invalidate outcomes and retain their diagnostic output.

- Enforce the single configured call-phase CPU limit, including subprocesses: rerun overruns once without workers after xdist stops, then fail persistent overruns or rerun failures. Pending CPU verdicts cannot emit suite pass receipts. Marker budgets and warning mode are removed; Hypothesis deadline handling is unchanged.
- Isolate stage-test plugins and inject CPU, load and free RAM so worker-pool scenarios are cheap and independent of the host.

## 0.7.0

- Recording completed suites costs the same per test however many suites run: it had added minutes to runs with thousands of tests.

- Share workspace selection and suite fingerprints between typecheck and tests for one gate run; reuse the parsed test-reader rules during planning.

- `--gate-runner-skip-long` keeps the `long` tests of a test file the change edits (against the merge base, untracked files included).

- Keep completed suites reusable after teardown errors and first-failure exits, excluding unfinished tests, deferred lanes and long-deselected suites on early exits. Report failing IDs for same-input flake detection and say when a run stopped early.

## 0.6.0

- Worker caps also respect available cores and RAM; a busy box can reduce a configured four-worker pool to one. Automatic sizing uses gate-runner's one-minute load budget; explicit pytest `-n` / `--numprocesses` still wins. Needs the load-aware gate-runner planner.
- Selection, fingerprints, read auditing and duration grouping follow uv workspace members; nested workspace selection accepts git paths relative to the repository root. Historical lock inputs resolve their own workspace layout.

- A test has a CPU time budget only where `test_budget_s` is set in the pytest config (or its `slow` mark names one), so a project that had none gets no new failure at release.
- Every pytest lane warns with the test name, CPU seconds and budget on overruns; `GATE_TEST_BUDGET=strict` fails them. Everyday runs disable Hypothesis deadlines, including explicit per-test settings, while strict runs retain them. Assertion failures and process timeouts remain failures.
- `run --pytest-args=--gate-runner-skip-long` deselects `long` independently of pytest's mark expression in every lane, without requiring marker registration in projects that do not use it. Clean fully deselected suites can receive receipts for that selection.
- Root test references and source globs no longer select package suites for private test edits; package test imports, paths and globs, shared helpers and concrete source readers remain effective, as do root test glob reads.
- additive ⇒ `run --stall S`, `run_tests(stall=300)`: stop stages without output or CPU progress, 0 disables; `Stage.stopped == "stall"` prevents pass receipts and reports the duration; wall/idle limits remain.
- Serial and quarantine pytest processes share one box-wide `serial` lease under `$GATE_LEASE_ROOT`; waits use gate notices outside stage timeouts, and a live `GATE_RUNNER_SERIAL` parent waives the lease for nested runs. Needs gate-runner with `serial_slot` in `plan` and stream-proc with `stall`.

- Private Python edits under a package's tests select its suite alone; dependency source, metadata and data still propagate. Declared file readers, imported test helpers and pytest plugins retain reader selection and receipt invalidation, including consumers outside the dependency graph.
- Selections estimated at 50 tests or fewer run without xdist even under a repo worker cap; explicit pytest `-n` / `--numprocesses` arguments take precedence over that cap. All paths, marks and stages still run.

## 0.5.0

- A change to a package's own `README.md` or `CHANGELOG.md` selects no package suite; markdown anywhere deeper in the package still does.
- A stage's stdout reaches the caller as pytest writes it, progress marks included (needs stream-proc with `on_stdout_chunk`); `--idle` and `run_tests(idle=)` default 600 -> 1200, above a 900 s test timeout.
- `plan` runs `uv export` only for the planned packages and their dependencies.
- Renamed from `any-gate-python` (2026-12-01, ADR 0008): package `gate-runner-python`, module `gate_runner_python` (`python -m gate_runner_python`), config `[tool.gate-runner.python]`, env `GATE_RUNNER_FULL`. Entries below keep the old name; old `any-gate-python-v*` tags stay.
- `run_tests` drops `PYTHONDONTWRITEBYTECODE` from the environment of every pytest process (agent hosts set it; each child Python then recompiled every import on every start, about 2x CPU on a2kay's server-starting tests, a2kay-8dei). Every other variable passes through unchanged.
- The reads audit counts `git rev-parse --show-toplevel`, `--show-cdup` and `--git-common-dir` in a file that spawns a subprocess as a hop to the repo root, so a test cannot read root files unseen by asking git for the root.

## 0.4.3

- `Rules.read_files` lists the repo through git (`gate_runner.changed.everything`: tracked plus untracked-not-ignored) instead of walking the filesystem, so ignored folders (`.claude/worktrees` with 170k files, `.venv`, `node_modules`) are never scanned: the gate no longer takes ~717s in a checkout with Claude session worktrees. `SKIPPED_DIRS` stays the non-git fallback and gains `.claude`.

## 0.4.2

- Measured pytest subprocess scenarios carry explicit slow-test budgets; their assertions and runtime behavior are unchanged.

- Failed uv exports and git commands use `any_printable.one_line` for their diagnostics, keeping the 200-character caps and exception types; terminal sequences vanish, controls and line breaks become spaces.

## 0.4.1

- Compact test output keeps the red run's full log: it is written beside its name and takes it only when the run failed (a green retry no longer overwrites it), and the held-back note shows the first failure's head, so the gate's kept log carries a real assertion.

## 0.4.0

- **Selection never answers "nothing changed" for "I do not know".** `changed_files(repo) -> list | None` and `merge_base(repo) -> str | None` come from `any_gate.changed` (one answer for every step): no upstream, or git failing, is None, and `affected`/`affected_packages(None)` select every suite (the `packages` command every package, a lock change none to read). A move counts both paths (`--no-renames`). `select._git` raises on a failed git. Before: no upstream fell back to HEAD, a clean merged tree selected nothing and `check` went green.
- Repo tests below subfolders of `repo-tests` are selected (`rglob`); a changed helper, fixture or conftest no `*` key names runs every repo test; `Rules.star_covers`.
- `reads_audit.audit` also checks each `no-effect` entry: a package test that finds the repo root and names a file below it in a string (not a comment or docstring) is a suite skipped on that file's change. `audit_repo_tests` reads tests in subfolders and reports an unnamed repo walk (`rglob`/`glob`/`iterdir`/`os.walk` on a path no string names) unless its key has `*` or `!*`.
- `reads` patterns that start with a glob no longer walk `.venv`, `.git` or cache folders (`rules.SKIPPED_DIRS`).
- **Key change (one-time rerun of every suite after the upgrade):** `fingerprint`/`plan` read a package's files as git tree and blob ids of the working tree (`any_gate.state.working_tree`: one temp index, one `ls-tree`) instead of opening every file of every closure per package. Outside git every file is still hashed. Gitignored files are no longer part of a key (before: any non-`__pycache__` file). Needs `any-gate` with `state.working_tree`.
- `plan --explain` prints `affected: N changed file(s): <first 5> (+M more)`, not every path.

- `packages [--all]`: the package directories a change reaches (the changed ones, their dependents, the lock read per package), for a step that runs once per package.

- `[tool.any-gate.python.repo-reads]`: each repo test file keyed by the paths it reads; a change runs only the tests whose reads it touched (unkeyed tests always run). `reads_audit.audit_repo_tests` keeps the keys true.
- `[tool.any-gate.python.reads]`: a root file -> the packages whose tests read it. A change selects those packages and their dependents (not every package); `fingerprint`/`plan` hash the mapped files into their readers' keys; an unmapped path still selects every package. `reads_audit.audit` is the fitness check that keeps the map true; `reach(rules=)` measures a rule set.

## 0.3.0

- Reads child output through `Captured` (stream-proc 0.13.0): git and uv text via `.text`, the `git archive` tarball as bytes; requires `stream-proc>=0.13.0,<1`. Contract unchanged.

## 0.2.0

- Breaking: `run_tests(..., env=)` is required (the environment the pytest processes get and `nice` is found on); the CLI passes `os.environ`. `nice` is found with `child_env.find`. Git and `uv export` run through `stream_proc.capture` with a timeout; the per-package export hash is `content_digest.digest_text(length=64)`, the same bytes. Depends on `child-env`, `content-digest`, `stream-proc>=0.10`. No suite key changes.
- `plan` prints an alarm to stderr when the change reaches more than half of the package suites (`wide_alarm`, on `any_gate.too_wide`); it does not fail.
- `run --nice N` (default 10) and `run_tests(nice=)` start every pytest process that many steps nicer, so a gate yields the box to what the owner waits on.
- Dev group: the package's tests run isolated (`uv run --isolated --package any-gate-python --group dev pytest packages/any-gate-python/tests`).

## 0.1.2

- The `pytest` extra declares `pytest-xdist` (the runner passes `-n` to the pytest of the project under test).

## 0.1.0

- Extracted from the shelf's `tools/affected.py`: the workspace graph, the lock read per package, the selection, the per-suite fingerprint and `--reach`.
- The repo's own path rules moved to `[tool.any-gate.python]` in the root `pyproject.toml`.
- The pytest runner: `python -m any_gate_python run [--workers --wall --idle --pytest-args] PATH...`, `any_gate_python.stages.run_tests(paths, *, cwd, workers, ...) -> Outcome(stages, tests)` (stages parallel, serial, quarantine; lanes by `any_gate_python.lanes_plugin`, not `-m`), moved from `any-gate`. The selection verbs are now `python -m any_gate_python plan [--plan --explain --reach N]`; the package depends on `any-gate` and `stream-proc`.

- 0.1.1: isolated per-package test runs; contract unchanged.
