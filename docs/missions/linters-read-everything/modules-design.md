# Every code file belongs to a module (shelf-qoh5.2): probe and design

Code: blueprint at origin/main 919cb3f0 (version 0.46.0), extracted to module-probe/main. Probe repo: module-probe/repo (built by mk.sh, then edited by hand).

## Proof: `[[module]]` lints nothing today

- `blueprint gate render` with and without `[[module]]` for `.a2kay/jobs`, `tools/hooks`, `.hidden`, `.hsh`, `js`: byte-identical output.
- `gate.module-declared` only asks for `<folder>/mod.just`.
- What a declaration can do today: a node module with a lockfile gets recipes; a module with matching plugin snippets gets those.

| planted case | ruff (whole / changed) | pyrefly | codespell whole / changed | shellcheck | other |
|---|---|---|---|---|---|
| `tools/hooks/*.py` | read / read | read | read / read (by code) | n/a | |
| `.a2kay/jobs/*.py`, `.hidden/*.py` | read / read | skipped, silent | skipped / read | n/a | `stack.hidden-files` listed nothing |
| same, `lint-paths=["src"]` | skipped / "skipped", exit 0 | skipped (`project-includes=["src"]`) | skipped | n/a | `gate.lint-paths-cover-python` fails; hidden-files reports the pyrefly gap |
| `tools/hooks/run.sh`, `.hsh/run.sh` | n/a | n/a | n/a | read | stack is auto-detected, not from the module |
| `tools/hooks/pre-commit` (bash shebang) | n/a | n/a | n/a | skipped (explicit path reads it) | only `stack.shell.strict-mode` sees it |
| python shebang file, no ending | skipped (explicit path reads it) | not probed | not probed | n/a | |
| `js/x.js`, node module, no lockfile | no step at all | | | | biome run by hand does find the errors |
| second node module with lockfile | no recipes: only the first (sorted) gets them | | | | |
| hidden node module (`.hweb`) | `mod .hweb` makes the whole justfile unparseable | | | | |

The table above is the python-at-root shape (shelf, ogy). With python in `backend/` (a2kay, fda; probe `module-probe/repo2`), root modules `tools/hooks` and `.a2kay/jobs` declared:

| run | result |
|---|---|
| `just lint`, `just typecheck all`, no `lint-paths` | both green: neither file is read |
| `ruff check ../tools/hooks/hook.py` from `backend/` | read, with backend's config (T100 reported) |
| `pyrefly check <file>` from `backend/` | **0 errors on a planted type error**: a file outside the config root gets pyrefly's "Default configuration" |
| same with `--config pyproject.toml` | error reported |
| `--config` plus `--search-path ../tools/hooks` | additive: the configured `search-path` still resolves |

Also:
- A sibling import (`from helper import y`) in a module with no project file: pyrefly `missing-import`, both explicit and whole-project. `--search-path <module>` fixes it.
- `pyrefly check <file>` reads hidden files. In `project-includes` a hidden folder is read only with `disable-project-excludes-heuristics = true`.
- Read only, not probed: a hidden python module with a snippet would break the justfile the same way (same `module_name`); workspace changed-mode `typecheck` passes only `packages/<pkg>/`.
- Biome run by hand (2.6.11 from fda's node_modules, `biome ci .`), not through the rendered recipe (no pnpm install).

## Design

One rule: blueprint computes the list of code files, assigns each to a module, and every linter gets that list as explicit paths. The row that judges ownership and the tools read the same list.

### Ownership

- Code file: tracked; ending `.py .pyi .sh .bash .bats .js .mjs .cjs .jsx .ts .tsx`, or no ending and a shebang. (The mission names `.py .sh .js .ts` and shebang.)
- Python file: needs a python `[[module]]` above it (the deepest wins). JS/TS: a node module. Shell: any module (shellcheck needs no project settings).
- Mixed folder (`.py` + `.sh` + `.js`): two rows on one path, one per language stack. `load_modules` rejects a repeated (path, stack), no longer a repeated path. A folder with only shell uses the new `stack = "shell"`.
- `path = "."` is allowed. Its files are really linted, because they are passed explicitly.
- `.config/blueprint/**` (blueprint's rendered code) is owned by blueprint itself and shellchecked. Without this, blueprint's own file fails its own row in 4 of 4 repos. It is ownership, not a loosening.
- No owner: the gate fails. Answers: a module; an `[[override]] id = "gate.code-owned" scope = "<glob>"` with reason, `expires`, `decided_by = "owner"`, `confirmed_on`; delete. The override also removes the file from the tools' lists. (Making the yes unforgeable is `qoh5.4`.)

```toml
[[module]]
path = "tools/hooks"
stack = "python"    # .py, and any .sh beside it

[[module]]
path = "tools/hooks"
stack = "node"      # its .js

[[module]]
path = "packaging"
stack = "shell"     # only shell
```

### Needed for the planted cases

| file | change | fixes |
|---|---|---|
| new `code_files.py` | tracked code files (git ls-files + shebang), owner of each, list per language minus overrides | all |
| `module_decl.py` | `MODULE_STACKS += "shell"`; repeated (path, stack); basename clash only for modules that render recipes | hidden/mixed/shell folders |
| `concerns/gate/gate_module_declared.py`, `gate.py`, `plugins/gate.toml` | new row `gate.code-owned`, every run; `mod.just` demanded only of modules that render recipes | undeclared anything |
| `concerns/layout/structure.py` | its `{path: stack}` dict must hold two rows per path | mixed folder |
| `gate_py.py` `_run_lint`, `_run_spell`, `format_` | targets = the module file lists, no `--force-exclude`; changed mode intersects gate_runner's changed list with them | `tools/hooks`, hidden `.py`, codespell on hidden, python shebang files, backend-shape root modules, narrow paths |
| `gate_py.py` new `typecheck` + `just/python.just` | `pyrefly check --config <stack manifest> --search-path <module>...` over explicit files | hidden `.py`, backend shape, sibling imports |
| `just/shell.just` + engine command; `render.py`; `stack_manifests.py` | `scripts` takes the shell list; rendered whenever a shell file is tracked | `pre-commit`, `.bats`, one-script folders |
| new repo-level step `js-lint` (same pattern as `scripts`) + `tool_versions.toml`, `tool_manifest.toml` | mise-pinned biome, rendered config, over JS/TS whose node module has no lockfile | loose `js/x.js` |
| `node_gate.py`, `module_parts.py` | every node module, not the first; `module_name` strips the leading dot and rejects a resulting clash | second and hidden node modules |
| `gate_hook.py` | same lists | commit-time parity |
| `step_inputs.toml` | `scripts`, `typecheck` also start on extensionless files and root module files | affected-only |

`js-lint` as one step needs no `mod.just` and no unique module name (per-module recipes would put `mod blueprint` beside the recipe `blueprint` in shelf).

Affected-only for typecheck (keep today's reach):
- Workspace: reached packages as now (`gate_runner_python packages`), plus the module files outside `packages/` when any package is reached or one of them changed. A `.` module expands to this, never to all 1,894 files.
- No workspace: the whole list whenever the step starts, as today.

### Follow-on, not needed for the planted cases

- Remove the `lint-paths` key and `gate.lint-paths-cover-python` (`config_removed.toml` migration text); the file lists supersede it.
- Report ruff `exclude` and pyrefly `project-excludes`/`includes` as dead config (`hidden_files.py`, `qoh5.3`).
- Biome/tsc include lists of locked node modules still narrow them (`qoh5.3`).
- `shell.py` rows read the same list.
- a2kay's two owner `detection` overrides (`build_app.sh`, `owner_install/update.sh`, expire 2027-04-12) stop meaning "not linted": shellcheck reads both files; the overrides only keep switching off the shell stack rows (shfmt, bats). If shellcheck is red there, fix the scripts or get a new owner yes.

Limits:
- Loose JS is linted, not type-checked. Loose `.ts` gets no `tsc`: decide whether that is enough.

Tests first, one per row of the two probe tables: each must be linted or fail.

## What turns red (unowned files with today's declarations, origin/main)

Count script: module-probe/count.py, refs as last fetched (no fetch). Counts unowned files, not lint findings. The script matches shell only against a shell stack, which would overstate if a python/node module covered an unowned shell file; none does today. `.config/blueprint/workspace-init` (1 per repo) drops out under the ownership rule.

| repo | SHA | code files | unowned |
|---|---|---|---|
| shelf (no modules) | 919cb3f0 | 1925 | 1925 |
| a2kay | 5ace09a4 | 1020 | 8 |
| ogy (no modules) | 8144bf79 | 452 | 452 |
| fda-docs-agent | bd71e1d | 286 | 13 |

shelf: `packages` 1799 (1781 py, 16 js, 1 sh, 1 shebang), `tests` 78, `evals/blueprint` 13, `tools/scan_rules` 6, `evals/architecture-review` 3, `evals/shelf-scan` 2, other `tools/*` one each (24 folders), `.config` 1, `skills/blueprint` 1, `evals/experiment-method` 1, root 1.
- After declaring `.` python: py and shell owned; 16 JS left (static-kit 14, mcp-app 1, blueprint tasks_board 1).

a2kay: `.a2kay/jobs` 2 py, `tools` 2 py, `tools/owner_install` 1 py 1 sh, `packaging` 1 sh, `.config` 1 (workspace-init).

ogy: `docs/design` 163 (77 js, 67 mjs, 15 ts, 4 py), `tests` 152, `src` 109, `evals/naming` 10, `scripts` 5, `skills/_fixtures` 5, `skills/panel` 3, `evals/T1-capture` 2, `.config` 1, `evals` 1, `skills/experimental-scientist` 1.
- After declaring `.` python: 159 JS/TS left, all in `docs/design/board`.

fda: `demo` 9 py, `backend/tests` 1 js, `backend/ui` 1 js, `hooks` 1 (shebang), `.config` 1.

Newly read files also bring findings not counted here: shelf `tests/` has never been type-checked (78 files), fixtures excluded by config today (shelf 8, ogy 11 under fixture folders) become readable unless overridden.

## Biggest doubt

The number of findings once every file is fed to every tool is unmeasured, pyrefly above all: shelf's 78 `tests/` files were never type-checked, and `--search-path` with many module folders can resolve same-named files (`helper.py`, `conftest.py`) to the wrong one. Run the file lists over shelf and ogy copies before building.

## Owner decision

May a `.` module adopt a new hidden folder silently (it is linted, nobody approved it as a code base)? Recommendation: yes. "Hidden folders get no rules of their own."
