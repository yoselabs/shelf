<!-- rendered by `blueprint gate render` sha256=a325ae7160dc3918: never edit -->
# Python conventions

Stack: python-uv. Gate: `just check`. One tool per role, strictest preset; always `uv run <tool>`, never a global interpreter or `pip`.

| role | tool | run by |
|---|---|---|
| toolchain | uv, committed `uv.lock`, declared Python range or `.python-version` | `uv sync --project python` |
| formatter | `ruff format` | `just format` (check in the gate) |
| linter | `ruff check`, the shelf's rule set from `[tool.ruff.lint]` | `just lint` |
| types | pyrefly, `preset = "strict"` | `just typecheck` |
| spelling | codespell | `just spell` |
| dependencies | deptry (unused, missing, transitive) | `just deps` |
| tests | pytest, strict markers, xdist | `just test` (the tests the change reaches; `just test-all` runs every one) |
| coverage | pytest-cov with a floor just below current | in `just test` |
| architecture | import-linter contracts in `[tool.importlinter]`; ruff TID251 banned-api for banned APIs | `just arch` (banned APIs ride `just lint`); see [architecture.md](architecture.md) |
| hooks | prek: ruff check and ruff format on staged `.py` | [gate.md](gate.md) |

Inner loop: just test                # the tests the change reaches; one file/test: `just test <path>` / `just test <path>::<name>`, path relative to the Python project directory containing `pyproject.toml`.

## Code rules

- `pathlib` over `os.path`; `from __future__ import annotations`; `X | None`.
- No comments, and no docstrings but those a program reads (tool, schema, CLI). Code that needs explaining gets renamed or rewritten.
- No `print` in library code → return values or log.
- Dependencies injected at the edge; no module-level I/O or global state ([testing.md](testing.md)).
- Every command answers `--help` with usage, changes nothing, refuses an unknown flag (ADR 0025): `parse_args`, never
  `parse_known_args`; keep `add_help`. Each console script has a test running it with `--help`
  (`stack.python-uv.cli-help-tested`). Agents probe with `--help` before use.
- Names: a domain term spelled as in `CONTEXT.md`; test names `test_<behaviour>`, never after a bead.

## Traps

- Mutable default argument → `None`, build inside.
- A test reading `HOME`, env or git config → scrub in `conftest.py`.
- `uv` picks another Python in a fresh worktree → commit `.python-version`.
- A linter or type checker may skip a hidden folder (a worktree under `.claude/`) → pass paths explicitly.
- A dependency added without `uv lock` fails the gate.
