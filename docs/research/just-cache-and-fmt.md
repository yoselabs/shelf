# Spike: `[cache]` and `just --fmt --check` on just 1.58.0

Bead shelf-zc4m.11, 2026-12-03. Binary: the pinned `.venv/bin/just` (`just 1.58.0`). Experiments ran in a scratch dir outside
the repo; each block below is a command sequence plus the observed output. No rendered template changed.

## Verdicts

| feature | verdict | reason |
|---|---|---|
| `[cache(inputs, outputs)]` as a gate skip | **refuse** | Inputs are literal files only (no glob, no directory), the recipe must be `[script]`, state is a new `.justcache` tree, and gate-runner already skips by input hash with receipts, whole-gate records and a push hook. It adds no skip gate-runner lacks and cannot express a package's inputs. |
| `[cache]` for a recipe that reads a few named files | **untested in a real gate** | Works as documented (below), but no shelf recipe has a fixed small input list that gate-runner does not already cover. Revisit only if such a recipe appears. |
| `just --fmt --check` | **do, as a blueprint row, not a gate step** | Exit codes are stable; but it checks one file and the rendered `base.just` is not fmt-clean today, so the row must come with a renderer fix. Not a gate step: the gate's lint step already owns the formatting and a root-only check is 9 ms but covers only `justfile`. |

## 1. `[cache]`

Setup: `set unstable` + `set lists`, `src.txt`, recipes marked `[cache(inputs=["src.txt"], outputs=["out.txt"])]` and `[script]`.

| case | command | observed |
|---|---|---|
| first run | `just build` | `RUN build` |
| second run, nothing changed | `just build` | silent: skipped |
| `touch src.txt` (mtime only) | `just build` | silent: skipped (content hash, not mtime) |
| content changed | `echo b > src.txt; just build` | `RUN build` |
| output deleted | `rm out.txt; just build` | `RUN build`: rebuilt |
| output content tampered (`echo X > out.txt`) | `just build` | silent: **not** rebuilt, `out.txt` stays `X`. Outputs are checked for existence only |
| no `outputs=` | `just noout` x2, change input, again | run, skip, run |
| recipe body edited | `just noout` | `RUN noout2`: body is part of the key |
| failing recipe | `just fail` x2 | runs both times, rc=1: failures are not cached |
| module recipe `sub::m` | run, run, change `../src.txt`, run | run, skip, run |
| `--no-cache` | `just --no-cache noout` | runs |
| `--clean` | `just --clean` | `removed 7 cache entries` |
| 3 parallel `just slow` (2 s body) | A, B, C started together | only A ran; B and C each exited rc=0 after 2 s: they wait, then skip. Output `out.txt` complete |
| recipe without `[script]` | `just lw` | `error: shell recipe lw has script recipe attribute cache` |
| glob input `"d/*"` | `just g` | `error: cache input does not exist: .../d/*` |
| directory input `"d"` | `just g` | `error: cache input is directory: .../d` |
| list of files `["d/a","d/b"]` | `just g` x2 | run, skip |

State is `.justcache/<sha256>.json` holding only `{"recipe":"noout"}`: a marker keyed by a hash of inputs plus body. It is a new
untracked tree that `.gitignore` would need.

Module trap: settings are per module. `sub/mod.just` with `[cache(inputs=["../src.txt"])]` fails with
`error: list literals require set lists` until the module itself declares `set unstable` and `set lists`. Every module that
uses `[cache]` needs both lines.

### Against gate-runner

| need | `[cache]` | gate-runner |
|---|---|---|
| inputs for a package (many files) | no glob, no dir: every file listed by hand | fnmatch globs in `.config/gate-inputs.toml`, rendered defaults |
| skip a step when nothing relevant changed | yes, per recipe | yes, per step, from the changed set |
| record that the whole gate passed this tree | no | yes (`gate_runner passed`; pre-push hook reads it) |
| per-step timing, budgets, logs | no | yes |
| detects tampered output | no | n/a |
| cost | `set unstable` in every module, `.justcache`, script-only recipes | none new |

Nothing in the first column is something gate-runner lacks. The one thing `[cache]` does well (skip an expensive recipe on content
hash, serialised across parallel runs) is the thing gate-runner already does at step level.

## 2. `just --fmt --check`

| case | observed |
|---|---|
| formatted file | exit 0, no output |
| unformatted (2-space body, 3 blank lines) | diff on stdout, `error: formatted justfile differs from original`, exit 1 |
| `--fmt` then `--fmt --check` | `--fmt` rewrites; second `--fmt` is byte-identical; `--check` exit 0 (idempotent) |
| `--unstable` needed? | no: `just --fmt --check` without it gave the same exit 1 on a diff. 1.58 does not gate it |
| speed on the shelf `justfile` | 0.009 s |
| shelf root `justfile` | exit 0 |
| rendered `.config/blueprint/python.just` | exit 0 |
| rendered `.config/blueprint/base.just` | **exit 1**: one extra blank line after `set minimum-version := '1.58.0'` |
| blueprint template fragments (`packages/blueprint/src/blueprint/just/*.just`) | `base.just`, `python.just`, `python_arch.just` exit 1 (placeholders and layout); not meaningful targets |

`--fmt` takes one file (`-f`); it does not follow `import` or `mod`, so a check over a repo is one call per file.

### Why a blueprint row and not a gate step

- A gate step costs a name, a budget, inputs in `.config/gate-inputs.toml` and a render in every repo. The check is a 9 ms
  property of files blueprint itself renders.
- The failing case today is a renderer defect (the blank line in `base.just`), not repo drift. The right fix is the renderer
  emitting fmt-clean output; then a blueprint audit row (`gate.just-fmt`: `just --fmt --check -f` over the root `justfile`, the
  rendered `.config/blueprint/*.just`, and each folder's `mod.just`) catches an agent's hand edit. That belongs with the
  existing blueprint gate step (which already checks the render), not a new step.

## Follow-up

Created under shelf-zc4m (bead title "Blueprint row gate.just-fmt"): the `gate.just-fmt` audit row plus the renderer fix (acceptance criteria on the bead).
No bead for `[cache]` (refused).
