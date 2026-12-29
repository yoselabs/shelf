# Test reach

Status: **candidate**. Shape: flexible. Protection is not yet earned by a live consumer.

- `run(root, node_ids, *, import_roots=("src",), exclude=("tests/",)) -> dict[str, Reach]`: one in-process pytest session over the files of `node_ids`; only the named tests run, each once; the repository's conftest and fixtures work. Coverage starts and stops around each test's call phase, so collection-time imports and fixtures' setup are not counted.
- `Reach(files, functions, passed)`: repo-relative POSIX files and `(file, qualified function)` pairs (py-symbols names) under `root`, minus the `exclude` prefixes; `passed` is true when the test's call and any setup or teardown passed.
- `files` includes module-level code executed during the call even when no function was entered.
- A missing node id or file yields `Reach(frozenset(), frozenset(), False)`. No node ids yields `{}`.
- `import_roots` are prepended to `sys.path` for the run, and modules loaded from under `root` are dropped before and after, so edited sources are re-read.
- `union(reaches) -> Reach`: set union; passed only when non-empty and all passed.
- `to_file_map(reaches)`, `record(root, test_files, *, import_roots)`: reach per test file (union over its tests); an uncollectable file maps to the empty set. `drift(old, new, *, threshold)`: `Growth(test_file, before, after, added)` for each file that gained more than `threshold` source files (a new file starts from zero; shrinking is ignored). `save`/`load`: sorted JSON. `python -m test_reach record|drift` wraps them; `drift` exits 1 when anything is flagged.
- `python -m test_reach impact PACKAGE SOURCE[::FUNCTION]`: collect and run the package's tests; report `goes` for target-only feature reach and `changes` for target plus other non-core reach. Core means strictly more than 25% of collected test cases execute a function (or a file-only unit). Features group same-directory `real_X.py`, `fake_X.py`, `X_results.py`, and `X.py`; function targets require an exact executed function. Also report every unexecuted Python source file, test without in-process source reach, and failed or unrun test. Output is grouped by test file, derived on stdout, never persisted. Exit 0 on passing tests, 1 on failed or unrun tests, 2 on invalid targets or unsuccessful/empty collection.

No consumer app is imported. Executable acceptance: `tests/`.
