# Tool adapters, experiment 1: measured (bead shelf-nbmm.95)

The port is on main already: `packages/blueprint/src/blueprint/tools/` (`base.Tool`, `ruff.py`, `biome.py`; commits 80069fe1 to 1eb71dff, 2026-12-17/18). This file measures it against the tree just before (80069fe1^), counting with `git grep` on `packages/blueprint/src`.

## Numbers

| measure | before (80069fe1^) | after (HEAD) |
|---|---|---|
| quoted config-file-name literals (`"ruff.toml"`, `".ruff.toml"`, `"biome.json"`, `"biome.jsonc"`), code lines | 18 in 12 files | 4, all in `tools/ruff.py` and `tools/biome.py` |
| same literals outside `tools/` | 18 | 0 (one docstring in `preset.py` names `ruff.toml`) |
| readers of ruff config (`hidden_ruff.py`, `ruff_rules.py`, `init.py`, `preset.py`) | each hand-listed the files, two of them in a different order | all ask `tools.ruff.resolve` |
| biome reader | `hidden_biome.py`, 28 lines | `tools/biome.py`, 29 lines (4 literal lines, 1 method) |
| ruff reader | `hidden_ruff.py`, 26 lines, merged the 3 files (wrong) | `tools/ruff.py`, 142 lines: resolve 14, `extend` chain and nested configs 80, the rest hider rules |
| files that mention `ruff` (any text) | 21 | 25 (adapter module, base, config_at, one test) |
| oracle: `test_hidden_files`, `test_ruff_extend`, `test_ruff_resolution`, `test_one_config_per_tool`, `test_stray_tool_config` | green | 51 passed |

## Literals vs methods (the pass line: 80% literals, at most 2 leftovers per tool)

| tool | facts | literals | methods |
|---|---|---|---|
| ruff | 14 | 12 | 2: file precedence (`resolve`), the `ALL` filter on per-file-ignores; the `extend` chain is new behaviour the paper tally lacked |
| biome | 11 | 8 | 3: first-file-wins, the `!` negation strip, the includes-gap (needs the file listing and the glob engine) |

Same as the paper tally of 2026-12-17: 20 of 25 literals (80%), biome 3 leftovers, ruff 2. The adapters import only `blueprint.config_at` and `tools.base`, not blueprint internals, so the stop condition did not fire.

## Honest costs

- Total lines went up (ruff 26 to 142). The growth is the `extend` chain and nested configs, a defect fixed, not port overhead. The pure move cost nothing (biome 28 to 29).
- File count that mentions ruff went up by 4. The win is places a fact lives, not files touched.
- The experiment 2 guard (an `any-arch` rule) is still unwritten. The literal count outside `tools/` is now 0 by grep, so the rule would pass; its false-positive rate stays unmeasured.

## Verdict

**Adopt for the other tools, as Python modules, scoped to file names and `hidden`.** Config-file literals went from 18 sites in 12 files to 4 in two adapter modules; two readers that disagreed now agree by construction; no new file open. Not a TOML descriptor: 5 of 25 facts are code, the includes-gap and precedence among them.

Next, in order: pyrefly (6 literal sites at baseline) and import-linter (2), then the guard rule to hold the 0.
