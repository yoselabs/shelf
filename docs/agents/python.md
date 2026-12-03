<!-- rendered by `blueprint gate render`: never edit -->
# Python conventions

Stack: python-uv. The gate is `just check`; this file is what to know before writing code.

## Tools per role

| role | tool | run by |
|---|---|---|
| toolchain | uv, committed `uv.lock`, declared Python range or `.python-version` | `uv sync` |
| formatter | `ruff format` | `just format` (check in the gate) |
| linter | `ruff check`, the shelf's rule set from `[tool.ruff.lint]` | `just lint` |
| types | pyrefly, `preset = "strict"` | `just typecheck` |
| spelling | codespell | `just spell` |
| dependencies | deptry (unused, missing, transitive) | `just deps` |
| tests | pytest, strict markers, xdist | `just test` (the tests the change reaches; `just test-all` runs every one) |
| coverage | pytest-cov with a floor just below current | in `just test` |
| architecture | import-linter contracts in `[tool.importlinter]`; ruff TID251 banned-api for banned APIs | `just arch` (banned APIs ride `just lint`); see [architecture.md](architecture.md) |
| blind spots | blueprint `blind-spots` step: a defect planted in a temp copy of every tracked `*.py` must be reported by pyrefly and ruff; exceptions in `.config/blind-spots/allow.toml`, each with a reason | `just blind-spots` |
| hooks | prek: ruff check and ruff format on staged `.py` | [gate.md](gate.md) |

Why: one tool per role, strictest preset.

Config that replaces a test (blueprint rows, no change to the code's syntax): the pyrefly kinds `unused-coroutine`, `explicit-any`, `no-any-return-explicit`,
`no-any-return-implicit`, `unused-ignore` and `unused-type-ignore` are `error`; ruff keeps B023, B006, RUF012, PLW0603, PLW2901, A001, F811 and
ASYNC selected. A repo with a pure core declares it (`[tool.blueprint.verify] pure-core = ["pkg.core"]`) and an import-linter `forbidden`
contract bans `time`, `os`, `socket`, `random` and `datetime` there; one that claims several OSes declares `platforms = ["win32", "linux"]`
and runs `mypy --platform <os>` for each (pyrefly does not apply typeshed's platform gating).

## Run

```bash
uv sync                  # environment from the lockfile
just check               # the gate: whole repo
uv run pytest path::name # one test while iterating; the gate still decides done
just test                # the tests the change reaches
```

Always `uv run <tool>`; never a global interpreter or `pip install`. Add a dependency with
`uv add` (`--dev` for tooling) and commit `uv.lock`.

## Versions

| file | rule |
|---|---|
| `.python-version` | one `X.Y` line; every run uses it (dev, agents) |
| `requires-python` | `">=X.Y"` in every pyproject, no upper cap, the pin inside it |
| `[tool.uv] required-version` | uv's floor; a different uv rewrites `uv.lock` |

Why: the shelf's ADR 0016. Change the pin and the floors together, then `uv lock`.

## Code rules

| rule | why |
|---|---|
| Full type annotations; no `Any` without a one-line reason; no `# type: ignore` without the error code and a reason | Strict types catch what tests do not |
| Suppress a lint rule per path in `pyproject.toml` with a reason, not inline `# noqa` | Inline hides where the rule is weakened |
| `pathlib` over `os.path`; `from __future__ import annotations`; `X \| None` over `Optional` | One style, fewer imports |
| Every command answers `--help` with its usage and changes nothing, and refuses an unknown flag (ADR 0025): `parse_args`, never `parse_known_args`; keep `add_help`. Each console script has a test running it with `--help` (`stack.python-uv.cli-help-tested`) | Agents probe a command with `--help` before using it; a2kay 2026-10: `serve --help` started a server that committed to main, and five sibling commands had the same shape |
| Dependencies injected at the edge (parameters, a factory); no module-level I/O or global state | Hermetic tests ([testing.md](testing.md)) |
| Comments say why (units, invariant, workaround with a link), never what; a docstring only states a public contract | The code already says what |
| No `print` in library code; return values or log | Output belongs to the surface |
| Dataclass or small class owns its derived state; do not pass loose dicts around | A dict has no contract |

## Layout and naming

| thing | convention |
|---|---|
| Source | `src/<package>/`, one concept per module |
| Tests | `tests/<mirrored source path>/test_<module>.py`; scenarios in `packages/<name>/tests/features/` |
| Names | modules and functions `snake_case`, classes `PascalCase`, constants `UPPER_SNAKE`; a domain term spelled as in `CONTEXT.md` |
| Test names | `test_<behaviour>`; never after a bead or fix |

## Traps

- Mutable default arguments: use `None`, build inside.
- A test reading `HOME`, env or git config: scrub in `conftest.py`.
- `uv` choosing a different Python in a fresh worktree: commit `.python-version`.
- A linter or type checker can skip a hidden folder (a worktree under `.claude/`): pass paths explicitly there.
- A dependency added without `uv lock` fails the gate.
