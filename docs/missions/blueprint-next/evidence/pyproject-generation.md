# Generating the standard-decided tables of a consumer's pyproject.toml (shelf-nbmm.171)

Measured 2026-12-19 on a scratch clone of fda-docs-agent (HEAD 3ba15e1), `backend/pyproject.toml`, 332 lines. Blueprint run from the
`feat/generate-pyproject-tool-sections` worktree. Nothing here is registered as a row: see "Owner decision".

## Classification of every table

Spans run from a header to the next header, so a table's comment and trailing blank line count with it. The 4 comment lines above `[project]` are metadata.

| class | tables | lines |
|---|---|---|
| Decided by the standard (blueprint holds every key and value) | `tool.ruff.lint` 64, `tool.pyrefly.errors` 19, `tool.shelf-size` 5 | 88 |
| Standard keys inside a mixed table | `tool.pyrefly` `preset`, `use-ignore-files` (2); `tool.pytest.ini_options` `timeout`, `filterwarnings` (2) | 4 |
| Owner's delta (repo-specific) | importlinter contracts 96, coverage 11, per-file-ignores 10, units `checks`+`rest` 18, waivers 17, `tool.ruff` 8, deptry 7, `tool.blueprint.test` 7, pytest 5, pyrefly 5, codespell 4, `tool.blueprint.gate` 4 | 192 |
| Project metadata | `project`, `build-system`, `tool.uv`, `build-backend`, `dependency-groups`, `uv.sources`, top comment | 48 |
| | | 332 |

Notes on the classes:
- `dependency-groups` pins (`ruff==0.17.6`, `pyrefly==1.5.2`, ...) match `tool_versions.toml`, but `uv add --dev` and the lock own them: metadata.
- `uv.sources` tags are written by `blueprint upgrade`: metadata.
- Decided-but-derived, not in the preset: `ruff target-version` and `pyrefly python-version` (from `requires-python`), `deptry known_first_party` (from the layout), `fail_under` (the owner's floor: delta).
- The `rest` unit's `reads` repeats the `checks` unit's (9 lines): the owner's value, written twice.

## Mechanism chosen: a generated block inside pyproject.toml

| | (a) marked block in pyproject.toml | (b) generated file read by path |
|---|---|---|
| ruff | native table in the file ruff reads | `extend` takes a path: a tracked file, or a gitignored one that breaks lint before bootstrap (pilots-shared-base.md) |
| pyrefly | native | no inheritance to rely on |
| pytest, coverage | native | `-c` and an rcfile replace the config, not merge it |
| new files per consumer | 0 | 1 per tool |
| profile role checks (`contains = "[tool.ruff.lint]"`, ...) | still hold: the block carries the real header | would fail: the text is in another file |
| `preset` drift, `ruff_rules`, hidden-file readers | read the parsed table: unchanged | `preset.check` reads the resolved file only, no `extend` chain: it would flip |

(a) wins: no file added, discovery untouched, every reader of the parsed document sees the same values.

The unit is a whole table, never a key: TOML defines a table once, so a block cannot share `[tool.ruff.lint]` with the owner's keys.
- A table equal to the standard is adopted into `# blueprint:begin <name>` ... `# blueprint:end <name>`.
- Any other table is the owner's delta: kept as written, named in the report (own key, missing key, own value), never overwritten.
- A comment inside the table also keeps it (the owner's words); a comment above the header stays.
- Subtables stay beside the block (`[tool.ruff.lint.per-file-ignores]`).
- Adoption is refused unless the parsed document is the same with only that table's own keys removed: no tool sees a difference.
- Lists compare as sets (rule order decides nothing). A long list wraps at 120 columns.
- A second generate returns the text unchanged. A hand edit inside a block is `stale` and rewritten.

The preset gained `[ruff-lint] preview, explicit-preview-rules` (the switches the selected preview rules need), read from the shelf's own `[tool.ruff.lint]`.

## Result on the scratch clone

| | before | after |
|---|---|---|
| lines in `backend/pyproject.toml` | 332 | 284 |
| hand-set lines (outside the markers) | 332 | 247 |
| `tool.ruff.lint` | 64 hand-set | 8-line block |
| `tool.pyrefly.errors` | 19 hand-set | 19-line block (one key per line) |
| `tool.shelf-size` | 5 hand-set | 6-line block |

Hand-set drop: 85, not the 100 asked. The whole-table limit caps this file at 88 (the three tables), minus the 3 blank separators that stay.
The remaining 15 need three more steps, each its own change:
- key-level regions inside mixed tables: 4 (pyrefly, pytest)
- a shared `reads` default under `[tool.blueprint.test]`: 9
- `target-version` and `python-version` derived from `requires-python`: 2

## Owner decision

A marked block in a consumer's `pyproject.toml` is a new convention (no marker exists there today: the AGENTS.md block and the just parts are separate files). So the mechanism stops at this evidence and `packages/blueprint/src/blueprint/pyproject_block.py` with its tests; no row is registered and `init._preset_text` still writes the plain tables. Open:
1. Adopt the marked-block convention for these three tables (ADR proposed, not written)?
2. A row `stack.python-uv.tool-tables-generated` fails on `adoptable` and `stale` and passes on `kept` (named), with the fix `pyproject_block.generate`; `init` then writes blocks. Registering it fails every consumer that carries these tables until applied, which is ADR 0042's intent.
3. Does the 85-line cut justify the convention, or wait for the three follow-ups that reach 100?
