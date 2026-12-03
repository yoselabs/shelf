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
lint-changed:
    #!/usr/bin/env bash
    set -euo pipefail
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
- Loops, multi-line shell → a shebang recipe (`#!/usr/bin/env bash`, `set -euo pipefail`).
- A dependency, or a recipe argument naming a recipe (`check: (steps "lint")`), is a graph edge.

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
  `GATE_STEP_BUDGET` (60 s) and the gate over `GATE_BUDGET` (180 s), prints each failed step's log.
- The record keys on the tree + the upstream merge-base, in the git dir all worktrees share; a rebase changes the key → the
  gate runs again.
- No python in the repo → the hook runs `just check` directly, no skip.

## Never bypass

| forbidden | do instead |
|---|---|
| `git commit --no-verify`, `git push --no-verify`, `SKIP=<hook>` | Fix the failure. Wrong check → change it in its own reviewed commit |
| Deleting or weakening a test to go green | Fix the code; a test goes only with proof it guards nothing |
| Inline suppression | One scoped config line with a reason |
| "It fails on main too" | Still not done: fix it, or open a bead and tell the owner |
| `just check` piped or redirected (`\|`, `>`) | Bare. Slow → background |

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

The justfile declares the oldest just it runs on, `set minimum-version := '1.58.0'` (`gate.just-minimum-version`): the rendered `base.just` carries it, and a repo that writes its own keeps it (just rejects a second). An older just then says which version it needs, not a parse error.

A parameter in a shell body is quoted (`gate.just-quoting`): `--scope '{{ scope }}'` or `{{ quote(scope) }}`, never bare `{{ scope }}`, which splits on spaces and expands globs. A variadic parameter (`+names`) is a list and stays bare; a parameter under `[arg('x', pattern='[a-z]+')]` is one word and may too. Python and node bodies are not judged.

A path named in a recipe comment exists (`gate.just-comment-paths`): comment drift (a `ui-test` comment named `ui/vite.config.ts` while the thresholds lived in `ui/vitest.config.ts`) is a finding. What counts as a path: one single-backtick word (`[\w.@/-]`) with a `/` in it that ends in a known file extension (`.ts`, `.toml`, `.just` ...) or in `/`. It resolves from the repo root, then from the folder of the module the comment sits in (`frontend/mod.just` and the parts it imports). Never judged: globs, URLs, `--flags`, `<placeholders>`, `$VARS`, commands (they have spaces), absolute and `~` paths, a bare `pass/fail`, a bare file name (`queue.py` is an example, not a reference), and a path git ignores (a build output a clean clone lacks). Unbackticked text is never read: write a path in backticks only when it is one. Widening (a word after the path must be inside the file) waits for a proof on more repos.

Every justfile is also what `just --fmt` writes (`gate.just-fmt`): the root justfile, the rendered parts and each folder's `mod.just`, one `just --fmt --check --justfile <file>` each. A diff on a rendered part is a renderer defect; on your own file, run `just --fmt --justfile <file>`.

A bash recipe is `[script]`, not a shebang header (`gate.just-script`): the rendered `base.just` (and each node module's body) declares `set script-interpreter := ['bash', '-euo', 'pipefail']` once, so a bare `[script]` body runs strict with no `#!` and no `set -euo pipefail` line. A repo that writes its own interpreter setting keeps it (just rejects a second). The row fails a bash shebang recipe, and a `[script('bash')]` where no setting exists: naming the interpreter there drops pipefail.

A parameter with a fixed set of words carries `[arg('scope', pattern='changed|all')]` (`gate.just-arg`): a value outside the set fails at parse time, naming the pattern, before the body runs. The rendered `scripts` and `deps` do; the row fails a recipe whose body compares a parameter against a word (`[ "{{ scope }}" = all ]`, `case`) with no pattern, and names the recipe and parameter. An `[arg]` naming a missing parameter is a just parse error, so the row reads not checked.

Recipe bodies are shellchecked (`gate.just-shellcheck`): the `scripts` step lints `*.sh` files, so a shebang-bash or `[script]` body was never reached. The row reads every such body from `just --dump`, replaces each `{{ expr }}` with one safe word (so a path or flag interpolation raises no finding, and SC2050 is ignored: `[ "{{ scope }}" = all ]` is a constant only because of the word), runs shellcheck once, and names each finding as `recipe:line SCxxxx`. A body that needs a word split carries `# shellcheck disable=SCxxxx` on the line above, with its reason on its own comment line. Python or other non-shell `[script(...)]` bodies are skipped. Not checked when shellcheck is absent (`just tools`); a repo's `.shellcheckrc` is passed through.

A code folder below the repo root is a just module named by its folder, never by its stack or framework: `.config/blueprint.toml` declares it, `[[module]]` with `path = "frontend"`, `stack = "node"` (or `python`) and optional `frameworks = ["react"]`. Render reads the declaration and nothing else: a node folder nobody declared renders no steps. `gate.module-declared` fails a detected code folder with no `[[module]]`, a declared folder that is missing, a declared module with no `<folder>/mod.just` (the repo's own file, created once by `blueprint gate render` for node, never overwritten; an agent's custom recipes go there) and a `name` that is not the folder's.

A plugin ships its commands as `.just` snippets: `snippets/<name>.just` in the plugin folder, named by a `[[snippet]]` (`name`, `stack`, optional `frameworks`) in its manifest. Render composes the snippets of each declared module's stack into `.config/blueprint/modules/<folder>.just`, in `(plugin, name)` order, so the root justfile calls them ad hoc as `<folder>::<recipe>`; an agent's own command goes in `<folder>/mod.just`, never overwritten. `gate.module-snippets` fails two snippets of one module defining one recipe, a `mod.just` that redefines a snippet's recipe, and a snippet that names a module's frameworks but a stack the module lacks.

## No CI

No GitHub Actions CI (shelf ADR 0027). The pre-push hook and `just check` on the pushing machine are the only enforcement →
`just check` before every push, never skip the hook. `.github/workflows` or `.github/actions` fails `gate.no-ci`: delete it.
A non-CI duty a workflow held (image publish, deploy, scheduled eval) → a local command or an owner decision; never keep a
workflow for it.

## Exceptions

An exception to a blueprint rule (an override, an ignored path in `docs/blueprint/blueprint.toml`) carries a reason + either
`expires = <date>` or `adr = "NNNN"` (an accepted ADR in `docs/adr/`). The gate reports one with neither, or naming a missing
or unaccepted ADR.

## Adding a check

Plant a violation → see the gate fail → add the check to `just check` (to a hook only if it takes seconds) → remove the
violation → see green.
