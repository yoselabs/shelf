# Gate time: where `just check` spends CPU (shelf-nbmm.152)

Measured 2026-12-19 on one box at load 16 to 53 (other gates running), so every number is CPU seconds (user + sys, children
included: `/usr/bin/time -l` per step; per test a pytest plugin reading `getrusage` SELF + CHILDREN around each test). Wall is
not reported: it moved 2 to 4x between runs. Tree: `origin/main` a1a0dc99, 113 packages, 12 971 tests.

## Per step, clean tree, one run of `just <step>` (before any change)

| step | CPU s | share of the steps below |
|---|---|---|
| typecheck (pyrefly, whole `packages` + `tools`) | 39.2 | 44 % |
| blueprint (guard, preset, render, 86 checkpoints) | 16.4 | 18 % |
| dep-audit | 2.2 | 2 % |
| secrets | 2.0 | 2 % |
| beads-lint | 1.9 | 2 % |
| lint-changed | 1.8 | 2 % |
| arch (import-linter) | 1.6 | 2 % |
| stdlib-shadow | 1.4 | 2 % |
| deps (nothing changed) | 1.3 | 1 % |
| size, tag-check | 1.1 each | 1 % each |
| scripts | 0.9 | 1 % |
| adr-check | 0.6 | 1 % |
| **steps total (no tests)** | **~71** | |

Every figure includes ~0.8 CPU s of `uv run` + `just` start-up, paid once per step.

Release-gate forms (`check-all`, whole repo, not per commit): lint 5.2, deps-all 51.0, size-all 3.1, secrets-all 8.1, scripts-all 0.8.

## The test step

A whole run (`pytest -n 6`, every default-lane test; 12 543 of 12 971 measured, the last ~400 serial or slow ones hung behind
the box's load and were killed): **1 985 CPU s**. `just check` runs only the suites a change reaches, so this is the ceiling, not the
typical cost. By package: blueprint 1 180 (59 %), git-porcelain 292 (15 %), gate-runner 140 (7 %), repo-root `tests/` 125 (6 %),
any-tracker 46, gate-runner-python 41, test-reach 21, stream-proc 19, everything else under 15 each.

Flat distribution: median test 3 ms; the slowest 10 are 12 % of the CPU, the slowest 100 are 33 %, the slowest 1 000 are 73 %.
There is no single fix. Heaviest files and tests:

| CPU s | what |
|---|---|
| 225 to 360 | `blueprint/tests/test_apply_plan.py` (17 tests, 13 to 20 s each; real audits twice per test, real tool probes: `git ls-files -z` 138x, `shellcheck`, `ast-grep` per test pair) |
| 151 | `git-porcelain/tests/test_git_contract.py` (653 scenarios x real/fake; `test_optionlike_revisions_leave_a_paused_rebase_intact` is 6 x 1.5 s) |
| 76 / 59 / 30 | `blueprint/tests/test_agents_docs.py`, `_templates.py`, `_legacy.py` |
| 62 | `gate-runner/tests/test_inputs.py` |
| 55 | `blueprint/tests/test_status.py` |
| 52 | `blueprint/tests/test_gate_units.py` |
| 46 | `any-tracker/tests/test_any_tracker_beads.py` (real `bd`, 20 s for `test_a_real_bd_meets_the_contract`) |
| 29 | `blueprint/tests/test_plan_predicts_reconcile.py` (3 tests) |
| 16 + 2 | `tests/test_root_reads_are_mapped.py` (static scan of every test file) |

906 blueprint tests sit at 0.2 to 1 s each (363 CPU s). Profiling `test_stack_and_survey.py`: each test is one full audit
(`runner.run`), 6 subprocesses per audit (`git ls-files`, `git grep`, tool probes), 5 TOML parses of the profile data per audit.

## Work done twice

| duplicate | where | CPU |
|---|---|---|
| The whole tree listed 29 times in the `blueprint` step: `mise_trust.diagnosis` ran profile detection before the walk cache opened | `__main__._blueprint`, `mise_trust.diagnosis` | ~4 s of 16 (fixed) |
| `**/pyproject.toml` pathlib glob from the repo root, uncached, walking `.venv` (once per audit, and in every blueprint test that audits a python repo) | `python_pin._ranges` | ~2 s per audit, ~25 % of the step under profile (fixed) |
| `uv run deptry` per package: 113 `uv` start-ups, each re-resolving the environment | rendered `deps` recipe | 13 of 51 in `deps-all` (fixed) |
| Profile TOML parsed 5x per audit, 318x in 64 audits | `profile_data.load_profiles` | ~4 of 16 s in a 60-audit test file (fixed) |
| Profile detection (`profile.detect`) run 17x per audit step: `agents_block._doc_names` calls it without the run's memo (15x), plus `diagnosis` | `agents_block.py:43` | est. 5 to 6 s of the 16 under profile (open) |
| 25 of the 64 root test files are whole-repo scans, each parsing the tree itself (ast.parse of every `src` file in `arch_*`) | `tests/test_arch_*.py` | 110 total (open: bead .61 owns moving them) |
| `typecheck` and `tests/test_typecheck_covers_workspace.py`, `tests/test_gate_covers_every_package.py`: coverage guards that read what the step already reads | root `tests/` | under 3 each, no cut |

No test was found that re-runs a step's tool for the same assertion (no `lint-imports`, `ruff` or `pyrefly` in pytest).

## Ranked cut list

| # | cut | saving (CPU) | risk | status |
|---|---|---|---|---|
| 1 | `blueprint` step: list the tree once (diagnosis inside the cache) | 16.4 to 11 (-33 %) | none: read-only, cache already proven by `test_walk_cache` | done |
| 2 | `python_pin._ranges`: cached `walk` instead of a `**` glob | 11 to 8 (-27 % more); every blueprint test that audits a python repo | low: same members found, `.venv`/`node_modules` no longer scanned (they cannot match a member pattern) | done |
| 3 | `deps`: one `uv run` around the xargs fan-out | 51 to 38 in `deps-all`; 0.2 s per reached package in `check` | low: same deptry command, same environment (root venv) | done |
| 4 | `load_profiles`: parse once per file stamp | ~25 % of a 60-audit test file | none: stamp is mtime + size, callers get a fresh dict | done |
| 5 | `agents_block._doc_names`: pass the run's memo to `detect` (17 detections to 1) | est. 4 to 5 of the 8 s left in `blueprint` | low | open |
| 6 | Make `test_apply_plan.py` hermetic: fake tool PATH instead of real `shellcheck`/`ast-grep`/`git ls-files` fan-out; one `agent_repo` template copied per test | est. 100 to 150 of 225 to 360 | medium: those tests are the proof the apply is safe; needs an owner-visible bead | open |
| 7 | `test_git_contract.py`: build the paused-rebase fixture once per module, copy per parameter | ~7.5 of 151 | low | open |
| 8 | Scan tests into the `arch` step with one shared AST read (bead .61) | est. 60 to 80 of the 110 in `tests/` per check that reaches them | medium | open (.61) |
| 9 | `typecheck` 39 s is pyrefly itself (no incremental mode): scoped to the packages the change reaches plus their dependents (the set `deps` reads); whole project only when every package is reached; `typecheck-all` for the release gate | 33.6 whole to 7.4 for a 3-package change (CPU s, user+sys, `/usr/bin/time -l`); same 0-error result, a planted strict error still fails | low: dependents included, same config; all 113 directories together give 287 suppressed vs 294 whole (the 7 are `tools/`, whole-run on any tools change) | done (shelf-nbmm.156) |
| 10 | Two gates share a box: tests tail waits behind load, not CPU | wall only | n/a | .127 |

Not touched: per-file test selection (bead .81).

## Implemented, before and after

| measure | before | after |
|---|---|---|
| `just blueprint` CPU s (clean tree) | 16.4 | 8.0 |
| `just deps-all` CPU s | 51.0 | 38.2 |
| `test_stack_and_survey.py` (130 audits) in-test CPU s | 32.7 | ~24.7 |

Guards added (each seen red first): `test_mise_trust.py` (diagnosis lists the tree once: 32 listings before, 1 after),
`test_python_pin.py` (member range still judged; no `**/pyproject.toml` glob), `test_profile_load_cache.py`.
The `deps` change is in the blueprint's `just/python.just` and re-rendered into `.config/blueprint/python.just`, so every consumer
gets it on its next render.
