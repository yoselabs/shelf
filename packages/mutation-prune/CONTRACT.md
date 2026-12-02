# Mutation prune

Status: **candidate**. Shape: flexible. Protection is not yet earned by a live consumer.

- `prune(cfg, domain, *, full=False) -> dict`: runs contexts, filter, generate, clean, stage A, stage B, decide and verify for one domain; writes `<out>/<domain>[-full]/{report.md,report.json,mutants.json,candidates.txt,kept.txt}`; edits no test and writes nothing into the checkout but the report.
- `PruneConfig(root, source, domains, tests_dir, cache_name, state_dir, out_dir, coverage_config, also_copy, tmp_root, workers)`: every path and name is a parameter; nothing names a consumer. An unknown domain raises `KeyError` before any work.
- Each mutant runs only against the tests whose coverage reaches its own lines (`covering`). Results are cached per mutant, keyed by its diff, its tests and their files.
- `run_mutant(...) -> (status, failed)`: `killed` only on pytest exit code 1; `survived` on 0; `timeout` when the limit passes; any other exit code is `error`. Stage A credits a timeout or error to every test that ran (safe for deleting); stage B counts only `killed` and `timeout` as detected.
- `select`, `greedy_cover`, `credited`, `covering` are pure and exported for tests.
- mutmut 3.8.0 and libcst are the optional `mutmut` extra, imported only to generate mutants.

No consumer app is imported. Executable acceptance: `tests/`.
