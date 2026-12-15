<!-- rendered by `blueprint gate render` sha256=726478c1659eaaec: never edit -->
# The gate

One command decides done; humans, agents and hooks call the same one.

| item | value |
|---|---|
| Command | `just check` |
| Runs | format check, lint, types, spelling, dependency hygiene, tests with coverage, architecture rules, `just blueprint` (stack list: the stack file) |
| Passes when | exit 0; cross-file checks cover the whole repo, per-file linters the changed files, nothing else skipped |

## Changed files and the whole repo

- Per-file linters (formatter, linter, shellcheck, spelling) run locally on the files changed against the base: committed on
  the branch, staged, unstaged, untracked-not-ignored; never deleted ones. Nothing to look at → skipped, one line says so.
- A linter's own config changed → it runs over everything. No base found → everything runs.
- Cross-file checks (types, architecture, dependencies) and `just check-all` → always the whole repo.
- **While working: `just check`** (tests the change reaches; skips a suite already green on the same input; seconds to a
  minute). **`just check-all`**: every test, coverage floor, minutes → only before a release tag. Never per task, commit or PR.

Selector: `python -m gate_runner changed` (`gate-runner`, a dev dependency pinned by git tag; `--help`). Prints the changed
files matching its globs, NUL-separated; everything on `--scope all`, a changed `--config` file, or no base. Each per-file
recipe gets a `-changed` twin, and `check` calls the twins:

```just
[script]
lint-changed:
    list=$(mktemp); trap 'rm -f "$list"' EXIT
    uv run python -m gate_runner changed --config pyproject.toml --config ruff.toml 'src/*.py' 'tests/*.py' > "$list"
    [ -s "$list" ] || { echo "skipped lint: no Python file changed"; exit 0; }
    xargs -0 uv run ruff check --force-exclude < "$list"
    xargs -0 uv run ruff format --check --force-exclude < "$list"
```

`spell-changed`: same, with `--config .codespellrc` and `xargs -0 uv run codespell < "$list"`. Keep whole-repo `lint` and
`spell`; `check-all` calls them.

## The runner

The gate is a `justfile`, run by `just` (shelf ADR 0023). Pin it per repo: Python `uv add --dev rust-just` → `uv run just
check`; other stacks `uvx rust-just@<version>` or brew. A Makefile-only gate fails `gate.runner`. Blueprint reads the graph
via `just --dump --dump-format json`, so:

- No backticks (`just --dry-run check` evaluates them; blueprint dry-runs `check`). Command output → inside a recipe body.
- Loops, multi-line shell → a `[script]` recipe: the root `set script-interpreter := ['bash', '-eu', '-o', 'pipefail']` (rendered) runs the
  body, so no shebang and no `set -euo pipefail` line. `[script('bash')]` alone leaves pipefail off: `gate.just-script` fails it, and a shebang bash recipe.
  A python or node shebang stays as written.
- A parameter the body compares against fixed words → `[arg('mode', pattern='fast|full')]` above the recipe: a bad value fails at parse,
  before the body runs (`gate.just-arg`).
- A dependency, or a recipe argument naming a recipe (`check: (steps "lint")`), is a graph edge.

## Code folders are modules

A code folder below the root is a just module named by its folder (`frontend`, never `node` or `react`). Declare it; blueprint renders only declared folders.

```toml
# .config/blueprint.toml
[[module]]
path = "frontend"
stack = "node"
frameworks = ["react"]
```

- `blueprint gate render` writes `.config/blueprint/modules/frontend.just` (the plugins' snippets for that stack and frameworks) and creates
  `frontend/mod.just` once: your own recipes go there, never in the rendered body. Run it as `just frontend::<recipe>`.
- A plugin adds a recipe to every matching module with a `[[snippet]]` in its manifest (`name`, `stack`, `frameworks`) and a `snippets/<name>.just` file.
  Two snippets may not define one recipe, and `mod.just` may not redefine a snippet's (`gate.module-snippets`).
- Two folders with one name (`web/ui`, `admin/ui`) are refused: rename one. A `name` key on a module is refused too.

## Steps declare their inputs

- Each step `check` hands to `steps` has its input files: blueprint's per-stack defaults (`.config/blueprint/step-inputs.toml`)
  + the repo's exceptions in `.config/gate-inputs.toml`.
- `lint = ["*.cfg"]` widens a default; a repo's own step declares its globs; `["*"]` = whole repo, needs a `[wide]` reason.
  Narrowing a default needs `[narrow] <step> = "<why>"`.
- No input changed since the upstream merge-base → the step is not started (no process, no file read). `check-all` runs
  every step (`steps-all`).
- No default and no entry → always runs; `gate.step-inputs` reports it (shelf ADR 0031).

## Generated files are current

A generated file (stylesheet, schema, samples) is committed → a change to its inputs comes with its regeneration. Declare
each generator in `pyproject.toml`; blueprint renders a `generated-<name>` step that runs it into a temp folder and compares:

```toml
[[tool.blueprint.gate.generated]]
name = "contract"
command = "uv run python scripts/contract.py --out {out}"   # {out}: a folder to write the outputs into, at their repo paths
outputs = ["contract"]                                      # files or folders
reads = ["src/*", "scripts/*"]                              # optional, fnmatch: what it reads; absent: the step runs on any change
```

Differs, missing, or left over (in an output folder, not generated) → fails, naming the fix: the same command with `{out}` = `.`.

## One box, many gates

Agents share one machine; a test run takes every core, so parallel gates slow each other and pushes time out. `gate-runner`
(dev dependency, pinned by git tag; `python -m gate_runner --help`) serializes them:

| piece | in the justfile | does |
|---|---|---|
| test slot | the test command runs as `python -m any_lease run --root <dir> tests 1 <label> -- <command>`, or via `python -m gate_runner test` | one test run per box; a second gate waits and names the holder |
| green record | `check`'s first dependency runs `python -m gate_runner start`; its body runs `python -m gate_runner passed --gate check` | records the tree a green `check` saw, if no file changed during the run |
| pre-push skip | hook entry: `uv run python -m gate_runner pre-push --gate check -- uv run just check` | no second run when the tree is clean and HEAD's tree is recorded; any doubt → runs |

- Only the expensive step takes the slot; parallel steps never wait on each other.
- `gate-runner steps` (the `steps` recipe: `python -m gate_runner steps --runner <just> <step>...`) points `GATE_NOTICE_FD`
  at the terminal (the "waiting" line shows; step output goes to its log). Prints one timing line, marks a step over
  `GATE_STEP_BUDGET` (60 s) and the gate over `GATE_BUDGET` (default: p90 of the last 20 same-step runs + 25%; none under 5 runs), prints each failed step's log.
- The record keys on the tree + the upstream merge-base, in the git dir all worktrees share; a rebase changes the key → the
  gate runs again.
- No python in the repo → the hook runs `just check` directly, no skip.

## Watching a running gate

`gate-runner steps` talks while it works, on stderr: line 1 `gate: run <id> logs <folder>`, then `gate NAME: running`, `skipped (why)`,
`pass Ns` or `FAIL (exit N) Ns` per step, and `still running Ns, last output Ns ago | log <path>` for a step silent 30 s. Step logs grow in
that folder as the step runs (`tail -f`); `summary.json` beside them, rewritten at every step end, is the status file: poll it when a call
cannot outlive the gate. `steps --plan` prints what would run and why, and runs nothing. A gate that must not queue takes
`--wait 0`: exit 75 and the holder's repo, branch, bead and steps. Exit codes: 0 pass, 1 a check failed, 2 usage, 70 the gate itself
failed, 75 busy.

## Never bypass

| forbidden | do instead |
|---|---|
| `git commit --no-verify`, `git push --no-verify`, `SKIP=<hook>` | Fix the failure. Wrong check → change it in its own reviewed commit |
| Deleting or weakening a test to go green | Fix the code; a test goes only with proof it guards nothing |
| Inline suppression | One scoped config line with a reason |
| "It fails on main too" | Still not done: fix it, or open a bead and tell the owner |
| `just check` piped or redirected (`\|`, `>`) | Bare. Slow → background |
| Running `just check` again to see a red step | Read its log; run again only after a fix |
| Running one part of the gate alone to call work done | `just check`, whole: parts are for iterating |

Only the owner may bypass.

## Hooks

- prek owns the hooks, from `.config/pre-commit-config.yaml` (ADR 0035). Install: `prek install -c
  .config/pre-commit-config.yaml` (prek finds no config there alone; the flag bakes `--config=` into every shim). A repo not
  yet moved keeps `.pre-commit-config.yaml` + plain `prek install`.
- bd never installs its own hooks: `bd init --skip-hooks`, never `bd hooks install` (bd's hooks beside another manager's
  silently stop blocking commits).

| stage | runs | why here |
|---|---|---|
| pre-commit | `bd hooks run pre-commit`, then the stack's fast checks on staged files | seconds |
| prepare-commit-msg, post-merge, post-checkout | `bd hooks run <event>` | keeps bd's data in step |
| pre-push | `bd hooks run pre-push`, `bd sync` (pull, conflict check, push with retry; fatal, exit code explained; offline: `BD_DOLT_PUSH_OPTIONAL=1`), then `just check` unless HEAD's tree already passed | heavy checks once per push, once per tree |

After a clone, in order, as plain commands (before `mise trust` every mise shim refuses, uv and just included):

1. `mise trust --yes && mise install --locked` (exact pins of `.config/mise.toml`, from `.config/mise.lock`; ADR 0024)
2. the stack's sync (python: `uv sync --locked`)
3. beads repo: `bd bootstrap` (its database comes from refs/dolt/data, not git)
4. `prek install -c .config/pre-commit-config.yaml`

LFS repo: `git lfs install --skip-repo` once per user. After a pin bump: `just tools`. Recipe: blueprint's
`recipes/pre-commit-config.yaml`; bd hooks first.

## Tool versions

- Every tool that builds or tests the repo (uv, just, prek, bd, an engine editor) → exact pin in `.config/mise.toml`, locked
  in `.config/mise.lock`. Never install one via brew, apt or a curl script for this repo.
- Agent CLIs (codex, claude code, opencode, gemini) → never pinned. Machine-owned tools (git) → a minimum (`git = ">=2.40"`).
- Bump = one commit: edit the version, `mise lock`, commit both.
- `.python-version` (uv) and `global.json` (.NET) keep their own pins; mise does not repeat them.

## No CI

No GitHub Actions CI (shelf ADR 0027). The pre-push hook and `just check` on the pushing machine are the only enforcement →
`just check` before every push, never skip the hook. `.github/workflows` or `.github/actions` fails `gate.no-ci`: delete it.
A non-CI duty a workflow held (image publish, deploy, scheduled eval) → a local command or an owner decision; never keep a
workflow for it.

## Exceptions

An exception to a blueprint rule (an override, an ignored path in `.config/blueprint.toml`) carries a reason + either
`expires = <date>` or `adr = "NNNN"` (an accepted ADR in `docs/adr/`). The gate reports one with neither, or naming a missing
or unaccepted ADR.

## Adding a check

Plant a violation → see the gate fail → add the check to `just check` (to a hook only if it takes seconds) → remove the
violation → see green.
