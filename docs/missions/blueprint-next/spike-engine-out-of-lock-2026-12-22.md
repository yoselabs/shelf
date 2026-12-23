# Spike: the blueprint engine outside the consumer's app lock (shelf-nbmm.221.3)

Correction 2026-12-23: the finding below that uv does not follow a git source's `workspace = true` links is false; see
[engine-one-rev-2026-12-23.md](engine-one-rev-2026-12-23.md).

Date: 2026-12-22. Owner's conditional yes: ADR 0018 and 0024 History, 2026-12-22 ("Yes to all four"): the engine may leave the
consumer's dependency lock if (1) `just check` is green in a fresh untrusted clone and (2) a tooling bump leaves the app's lock unchanged.

## Verdict: GO

Both conditions met on a real consumer (a2kay), with a seam of about 40 changed lines in the engine. The key unknown is answered:

- `gate-runner-python` does **not** need to import in the app environment. Nothing in the app imports `blueprint`, `gate_runner` or
  `gate_runner_python` (grep of a2kay: zero imports). The one thing that must run inside the app's pytest is the lanes plugin, and it
  imports only pytest and the stdlib. It ships as a standalone file and reaches the app's pytest by `PYTHONPATH`.
- The real coupling is the other direction: the engine runs the stack's tools (ruff, codespell, coverage, pytest) as
  `sys.executable -m <tool>`. With the engine in the app lock, "the engine's python" and "the app's python" are one interpreter, which
  hid the coupling. Out of the lock they are two, and eight call sites must name the app's.

## What I ran

Consumer: a2kay `origin/main` a854b8dd (blueprint 0.45.3), fresh `git clone` into the scratchpad. Never the main checkout.

| step | what | result |
|---|---|---|
| control | fresh clone, `workspace-init`, `just check` | red on 2 steps, both unrelated to the engine: `blueprint` row `backlog.no-duplicate-remote` (a2kay's `.beads/config.yaml` `sync:` block repeats the git origin) and `dep-audit` (pillow 13.0.0 CVE). 20 of 22 steps green, the test step ran 86 of 86 suites |
| strip | removed `blueprint`, `gate-runner-python`, `gate-runner` and their three `[tool.uv.sources]` lines from `backend/pyproject.toml`; `uv lock` | lock 227 to 223 packages: removed `blueprint`, `gate-runner`, `gate-runner-python`, `any-agent-session`; pure deletion, nothing re-resolved |
| engine env | new `.config/blueprint/engine/{pyproject.toml,uv.lock}` (`package = false`, `requires-python = "==3.12.*"`): deps `blueprint`, `gate-runner`, `gate-runner-python`, `any-knowledge`; 14 locked packages | the app venv cannot import `blueprint`, `gate_runner` or `gate_runner_python`; the engine venv can, and cannot import `a2kay` |
| re-render | `uv run --project .config/blueprint/engine --frozen blueprint gate render` with the seam patch | all rendered `.just` parts now call the engine project; `just render` (`--check`) green |
| fresh clone | engine and app venvs deleted, `sh .config/blueprint/workspace-init` | untrusted mise config: exit 3 with the diagnosis (unchanged behaviour). With `MISE_TRUSTED_CONFIG_PATHS=<clone>` for one run: mise install, `uv sync` (app), `uv sync engine` (new stage), pnpm, bd bootstrap, prek all ok |
| gate | `just check` | red on the same two steps as the control, one new row (below). All 20 other steps green incl. lint-changed, typecheck, deps, test (86/86 suites through the engine's `gate_runner_python run` into the app's pytest), arch, secrets, frontend |
| bump | engine source rev moved (blueprint 0.45.3 to 0.45.4), `uv lock` in the engine folder, `uv sync` | engine reports blueprint 0.45.4; `backend/uv.lock` and `backend/pyproject.toml` byte-identical (md5 before and after); `uv lock --check` green; `just render` green |

New row that failed only out of the lock: `layout.no-stray-pyproject`: the engine's `pyproject.toml` under `.config/blueprint/engine/`
counts as "Python code with no Python". The row needs to know the engine folder. Nothing else changed verdict (133 pass, 2 fail vs
134 pass, 1 fail in the control).

Not clean: the control is not green on a2kay main today, so "green" here means "same red set as the control, plus the one explained row". The two
reds are a2kay's own state (a clone-time `.beads` artifact and a live CVE), not the engine. Both are independent of this design.

## Evidence that is weaker than it looks

- The engine came from a local git repo (`file://`) of a scratch snapshot of tag blueprint-v0.45.3 with the seam patch, not from the
  network tag. Resolution and build of the 11 shelf git sources worked the same way as a2kay's existing sources.
- "Untrusted" was handled the documented way (`MISE_TRUSTED_CONFIG_PATHS`, owner-yes substitute for one run). I did not make mise trust a config.
- The `just check` timings (7:38 control, 14:25 out) are not comparable: the second run waited 155 s for the shared gate slot and ran on a loaded machine.

## The seam, as built in the spike (what the migration must do for real)

1. `blueprint.app_env.python(repo)`: the app interpreter, `<python folder>/.venv/bin/python`, else `sys.executable` (so an engine still in a
   lock keeps working). Used at: `gate_py` (ruff check, ruff format, codespell), `gate_hook` (ruff in the commit hook), `gate_fix`
   (ruff), `gate_test` (coverage report). Not yet done: `unit_runner` (coverage run and combine, 3 sites; a2kay does not measure coverage in the gate).
2. `gate_test` hands the app interpreter to the runner as `GATE_RUNNER_PYTHON`; `gate_runner_python run` passes it to `run_tests(python=...)`.
3. `gate_runner_python/lanes_plugin.py` becomes `gate_runner_python/_plugin/gate_runner_lanes.py` (a folder with no `__init__`); stages pass
   `-p gate_runner_lanes` and prepend that folder to the child's `PYTHONPATH`. The plugin must stay stdlib plus pytest only. xdist stays what it
   is today: a dev dependency of the app (`pytest-xdist`), a stack tool.
4. Render: every `uv run [--project <app>] [--frozen] python [-I] -m (gate_runner|gate_runner_python|blueprint.*)` and `uv run ... blueprint ...`
   becomes `uv run --project {{ justfile_directory() }}/.config/blueprint/engine --frozen ...` (spike: a regex in `render._in_python_folder`
   and `hook_config.recipe_text`; the real change renders the target instead of rewriting text). `uv run pyrefly|pytest|deptry|lint-imports`
   stay on the app project. The `.pre-commit-config.yaml` recipe changes the same way (the spike hand-edited the rendered hook file, not
   exercised by a commit or push).
5. `workspace-init` gets one stage, `uv sync --locked --project .config/blueprint/engine`, before the parallel gate steps (without it the first
   parallel steps race to build the engine venv, the reason the app has the same stage).

## Findings that change the design

- `blueprint` declares zero dependencies but needs `any-knowledge` at render time (`template.py:28`, `find_spec("any_knowledge")`; the render
  fails with "agent-doc templates unavailable"). Out of the lock this is no longer hidden by the app listing it. Declare it in
  `packages/blueprint/pyproject.toml` (or make the engine a meta-package, below).
- The engine closure is 13 packages: `blueprint`, `gate-runner`, `gate-runner-python`, `any-knowledge`, `any-agent-session`, `any-lease`,
  `any-printable`, `async-scope`, `atomic-io`, `child-env`, `content-digest`, `process-lock`, `stream-proc`. Each needs its own
  `[tool.uv.sources]` git line because uv does not follow a git source's `workspace = true` links. Eleven source lines naming one tag is the
  same "many numbers" problem as D9 inside the engine folder. Fix: publish a meta-package `blueprint-engine` in the shelf whose
  dependencies pin that closure, so the consumer's engine pyproject is two lines (one dependency, one source) and the lock is the only other state.
- `uv run --project X` reads `.python-version` from the current directory, not from X. The first engine lock resolved on CPython 3.15 until
  `requires-python = "==3.12.*"` pinned it. The engine's interpreter is the engine's own business and a repo with no Python at all (D2) now
  gets a working gate: only uv is needed.
- `any-dev` (`python -m any_dev`, the dev session) and `any-knowledge` stay in the a2kay app group in this spike. `any-dev` starts the app's own
  services and needs the app's environment; it is a candidate to move, not part of this decision.
- `blueprint.dep_audit` and the other `python -I -m blueprint.*` steps ran from the engine env and audited the app's lock correctly (same pillow
  finding as the control).

## Not verified

- fda-docs-agent or any second consumer; a repo whose Python folder is `.` (the regex form for `folder == "."` is untested); a repo with no
  Python at all (D2 is plausible, not proven).
- CI (GitHub workflows that run `just`), an offline run after `workspace-init`, a linked git worktree (the app interpreter is found at
  `<folder>/.venv/bin/python`; `UV_PROJECT_ENVIRONMENT` set elsewhere would break it), the pre-commit and pre-push hooks as installed.
- Coverage-measuring consumers (`unit_runner`, `[tool.blueprint.test] coverage`).
- The rest of the audit rows that assert the engine is a dev dependency: none failed on a2kay besides the one above, but a2kay is one repo.

## Minimal design (GO)

- Where the engine lives: `.config/blueprint/engine/{pyproject.toml,uv.lock,.python-version}` in each consumer. Committed. Own lock, own
  interpreter (3.12), not the app's.
- How it runs: `uv run --project <repo>/.config/blueprint/engine --frozen <engine command>`; the app's tools through the app interpreter.
- Bump: edit the one `blueprint-engine` rev, `uv lock` in the engine folder, `uv sync`. The app lock is not touched (proved by md5 above).
- Fresh clone: `workspace-init` syncs the engine env. Untrusted mise behaves as before.
- Compatibility: `app_env.python()` falls back to `sys.executable`, so a consumer with the engine still in its lock keeps running until it migrates.
- Decision text to amend (when this lands, not before):
  - ADR 0024, Decision: add "the engine (blueprint, gate-runner, gate-runner-python and their closure) is not a repo tool and not a dev
    dependency: it lives in its own project at `.config/blueprint/engine` with its own lock. Stack tools (ruff, pytest, codespell, pyrefly,
    deptry, import-linter, pytest-xdist) stay locked dev dependencies of the app; the engine runs them through the app's interpreter."
    Delete the 2026-12-22 line "The decision text changes when the spike is green" and replace it with a History line pointing at this file.
  - ADR 0018, Decision, first bullet: "A consumer pins the whole shelf by one blueprint tag" becomes "pins the engine by one rev in its engine
    project" (one number, in the engine pyproject; the lock holds the closure). "The pin is the rollout" stays true. Add under Consequences:
    a bump changes the engine lock only; shelf libraries the app imports (any-markdown, ...) keep their own pins and move on their own schedule.
  - ADR 0024, Rejected / History: record that `uvx` or `uv tool run` stay forbidden in recipes; the engine is a locked project, not a fetch.

## Beads the migration needs (to file; not filed here)

| # | change | closes or folds |
|---|---|---|
| 1 | `blueprint.app_env.python`, replace the 8 `sys.executable -m <tool>` sites, `GATE_RUNNER_PYTHON`, standalone `gate_runner_lanes` plugin | key unknown; D5 partly |
| 2 | render targets: engine project for engine commands in `.just` parts, hook recipe, `dev.just`/`guards`/`images`/`workflows` parts; no regex rewrite | D1 |
| 3 | `blueprint-engine` meta-package (declares `any-knowledge`, the full closure) + `[tool.uv.sources]` one rev | A12, D9 |
| 4 | `workspace-init` engine sync stage; `blueprint apply` writes the engine project and lock for a repo | D1, D2 |
| 5 | audit rows: `layout.no-stray-pyproject` exempts the engine folder; add `engine.locked` (engine lock exists, `uv lock --check` clean) and retire rows that require engine packages in the app's dev group (`tools.locked-tools`, shelf-snapshot pin rows: re-point at the engine rev) | D1 |
| 6 | migration step for existing consumers (a2kay, fda-docs-agent, ogy): move the three dev deps and their sources to the engine project; one PR each | D1 |
| 7 | `unit_runner` coverage sites on the app interpreter; test a coverage-measuring consumer; test `folder == "."`, a linked worktree, CI | closes the "not verified" list |
| 8 | hook `--frozen` parity (every `uv run` hook entry) | C11 |
| 9 | ADR 0024 and 0018 decision text amendments above | the owner's condition |

D5 (`--help` routes) is not closed by this: the PYTHONPATH no-install help line becomes either engine-project form or goes; decide in bead 2.

## Where the evidence lives

Scratch only (will not survive a reboot): `/private/tmp/claude-501/s/537870352623/scratchpad/`: `a2kay-clone` (control), `a2kay-out` (engine
out of lock, branch `spike-engine-out`, uncommitted), `engine-src` (the seam patch, 4 commits), `baseline-check.log`, `out-check.log`.
