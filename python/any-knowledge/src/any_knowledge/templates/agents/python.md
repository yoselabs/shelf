# Python conventions

Stack: python-uv. Gate: `just check`. One tool per role, strictest preset; always `uv run <tool>`, never a global interpreter or `pip`.

| role | tool | run by |
|---|---|---|
| toolchain | {{toolchain_tool}} | {{toolchain_run}} |
| formatter | {{formatter_tool}} | {{formatter_run}} |
| linter | {{linter_tool}} | {{linter_run}} |
| types | {{types_tool}} | {{types_run}} |
| spelling | {{spelling_tool}} | {{spelling_run}} |
| dependencies | {{dependencies_tool}} | {{dependencies_run}} |
| tests | {{tests_tool}} | {{tests_run}} |
| coverage | {{coverage_tool}} | {{coverage_run}} |
| architecture | {{architecture_tool}} | {{architecture_run}} |
| hooks | {{hooks_tool}} | {{hooks_run}} |

Inner loop: {{inner_loop}}; one file/test: `just test <path>` / `just test <path>::<name>`, path relative to the Python project directory containing `pyproject.toml`.

## Code rules

- `pathlib` over `os.path`; `from __future__ import annotations`; `X | None`.
- No comments, and no docstrings but those a program reads (tool, schema, CLI). Code that needs explaining gets renamed or rewritten.
- No `print` in library code → return values or log.
- Dependencies injected at the edge; no module-level I/O or global state ([testing.md](testing.md)).
- Every command answers `--help` with usage, changes nothing, refuses an unknown flag (ADR 0025): `parse_args`, never
  `parse_known_args`; keep `add_help`. Each console script has a test running it with `--help`
  (`stack.python-uv.cli-help-tested`). Agents probe with `--help` before use.
- Names: a domain term spelled as in `{{glossary_file}}`; test names `test_<behaviour>`, never after a bead.

## Traps

- Mutable default argument → `None`, build inside.
- A test reading `HOME`, env or git config → scrub in `conftest.py`.
- `uv` picks another Python in a fresh worktree → commit `.python-version`.
- A linter or type checker may skip a hidden folder (a worktree under `.claude/`) → pass paths explicitly.
- A dependency added without `uv lock` fails the gate.
