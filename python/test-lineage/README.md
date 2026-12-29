# test-lineage

**Which tests guard which function, measured by the test file's own imports.** Two reads of a Python code base:

- `rank`: functions ordered by the unit tests aimed at them. A test's *act target* is the last call into the code
  before its first assert, resolved through the test file's imports: a name the test defines or imports from outside the code
  (a helper, the stdlib) is never the act, even when a function of the same name exists in the code. A call-name heuristic got 38% of
  attributions wrong on a2kay; this resolves them.
- `change`: every function whose body or signature differs from a base (default: merge-base with `main`, working tree
  included), its shape before and after (cc, branches, statements, fan-out, IO kinds) and the tests aimed at it. A row is
  flagged only on growth past a cap: cc above 10, fan-out above 12. IO gain is a note, never a gate. `change` reports and exits 0; `gate` exits 1 on a flag.

Default view: `rank` prints a Markdown table of the most-aimed functions on stdout.
Opt-ins: `--package A,B`, `--src DIR`, `--tests DIR`, `--top N`; `change --base REF --head REF`; `gate` exits 1 on a flagged row.

```bash
test-lineage rank . --package shop
test-lineage gate . --base main
```

```python
from pathlib import Path
from test_lineage import rank, change_report

rank(Path("."))[0]                    # most-aimed function: key, shape, aimed, tests
change_report(Path("."), base="main").n_gate
```

## What it does not measure

- **Static.** No coverage run: a test can be credited with a function it never executes (a skipped or marked test still counts).
  The a2kay original intersected with per-test coverage; that index (`build.py`) is out of scope here.
- Unit tests only attribute through calls the test makes itself; a test acting only through a helper resolves to nothing.
- `x.method(...)` on an object of unknown type resolves only when exactly one method of that name exists in the code.
- IO kinds go by callee name and are blind behind injected collaborators.
