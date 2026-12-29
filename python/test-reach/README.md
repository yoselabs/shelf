# test-reach

Stop guessing which code a test proves. Run named pytest tests in one in-process session and get, per test, the
functions it executed and whether it passed. Coverage is measured around each test's call only, so imports at
collection never count as behaviour. Uses py-symbols to map executed lines to qualified functions.

Default view: `Reach` values per test; `impact` prints a short report grouped by test file.
Opt-ins: file-map recording and drift comparison; a qualified function target narrows the impact report.

```python
from pathlib import Path
from test_reach import run, union

reaches = run(Path("."), ["python/tests/test_fee.py::test_late_fee"])   # import_roots=("src",), exclude=("python/tests/",)
reaches["python/tests/test_fee.py::test_late_fee"].functions            # frozenset({("src/app/fee.py", "late_fee")})
union(reaches.values()).passed                                   # every test passed
```

| call | job |
|---|---|
| `run(root, node_ids, *, import_roots=("src",), exclude=("python/tests/",))` | run each `path::name` once; `{node_id: Reach}`. `import_roots` are put on `sys.path` (repo modules are forgotten before and after, so edits are seen); `exclude` prefixes are dropped from the result |
| `Reach(files, functions, passed)` | repo-relative files and `(file, qualified function)` pairs; `passed` is true when the call, setup, and teardown passed |
| `union(reaches)` | one entry's reach over its tests; passes when there is at least one and all passed |

A node id that does not exist, or whose file is missing, returns not passed with nothing reached; it never stops
the session. `run` runs pytest in the calling process: call it from a tool, not from inside a running test session
that measures coverage itself.

## Reach per test file, recorded and diffed

```bash
python -m test_reach record . --out .reach/reach.json python/tests/test_a.py python/tests/test_b.py   # refresh the map: test file -> source files executed
python -m test_reach drift  . --baseline .reach/reach.json --threshold 5 python/tests/test_a.py  # exit 1 and list files that gained more than 5 source files
```

`record`, `drift`, `to_file_map`, `save`, `load` are the same steps as library calls. The map is sorted JSON, so a diff of
two records is a diff of reach. Derive it locally; do not commit it (a record from another commit is stale).

## Which tests go or change with a feature

```bash
python -m test_reach impact python/git-porcelain src/git_porcelain/real_checkout.py
python -m test_reach impact python/git-porcelain src/git_porcelain/real_checkout.py::checkout
just test-impact python/git-porcelain src/git_porcelain/real_checkout.py
```

`impact PACKAGE SOURCE[::QUALIFIED_FUNCTION]` collects all tests under the package's `python/tests/`, runs them with the
existing per-call recorder, and compares their reach within `src/`. Paths in the target and report are package-relative.
It prints the derived answer to stdout; it writes no reach map. Never commit a measured report.

- **goes**: the test reaches the target feature and, after removing shared core, reaches only that feature.
- **changes**: the test reaches the target feature plus other non-core code.
- **Shared core**: a function executed by strictly more than 25% of collected test cases, including parameterized cases.
  File-only execution uses a file unit when no function in that file was reached. Core is removed only when judging
  other features; a core target still selects the tests executing it.
- **Feature X**: `real_X.py`, `fake_X.py`, `X_results.py`, and `X.py` in the same directory. A file target selects
  tests reaching any member; a function target selects only tests executing that exact file and qualified function.
- **unexecuted source**: every Python file under `src/` with no recorded call-phase execution, including initializers.
- **no in-process reach**: collected test cases reaching no package source during their call, including static checks,
  subprocess-only tests, skipped tests, and tests using source only during fixture setup.
- **failed or not run**: tests without a passing execution; exit 1. Invalid targets, failed collection, or no collected
  tests produce a diagnostic and exit 2. A completed report with all tests passing exits 0.

These groups describe observed execution, not proof that a test can safely be deleted. Collection imports, fixture
setup, teardown, and subprocess execution are outside the measurement. `Reach.files` includes module-level code
executed during a test call, even when no function was entered.
