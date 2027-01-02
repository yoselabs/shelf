# rendered by `blueprint gate render` sha256=7dd1e92b84a26d5d: never edit
# Rendered by `blueprint gate render` -- never edit this file; `blueprint gate render` rewrites it and `just render` fails on any difference.
# The base of this repo's gate. The repo's own `justfile` imports it and owns everything else: `check-extra` is the extension point
# for one more step, and `[tool.blueprint.gate]` in pyproject.toml holds its paths and extra steps. A recipe of the same name replaces one here only
# through a declared override (gate.recipe-shadowing).
#
# No backticks anywhere: `just --dry-run` evaluates them, and blueprint's gate.one-command dry-runs `check`.

set minimum-version := '1.58.0'

set script-interpreter := ['bash', '-euo', 'pipefail']

unexport GIT_DIR
unexport GIT_WORK_TREE
unexport GIT_INDEX_FILE
unexport GIT_PREFIX
unexport GIT_COMMON_DIR
unexport GIT_OBJECT_DIRECTORY
unexport GIT_ALTERNATE_OBJECT_DIRECTORIES
unexport GIT_NAMESPACE
unexport GIT_IMPLICIT_WORK_TREE

# The gate: every step at once (`steps`), one timing line, a warning for a step over its budget. A green run records the tree it
# checked (gate-runner), so the pre-push hook does not run it again on that tree.
[group('gate')]
check: gate-start beads-lint (steps "blueprint" "secrets" "js-lint" "lint-changed" "typecheck" "deps" "test" "stdlib-shadow" "dep-audit" "arch" "scripts" "typescript::lint" "typescript::types" "typescript::deps" "typescript::arch" "typescript::test" "typescript::dep-audit" "typescript::build-check" "briefing::lint" "briefing::types" "briefing::deps" "briefing::arch" "briefing::test" "compare::lint" "compare::types" "compare::deps" "compare::arch" "compare::test" "contract::lint" "contract::types" "contract::deps" "contract::arch" "contract::test" "factory::lint" "factory::types" "factory::deps" "factory::arch" "factory::test" "feature::lint" "feature::types" "feature::deps" "feature::arch" "feature::test" "floor::lint" "floor::types" "floor::deps" "floor::arch" "floor::test" "kit::lint" "kit::types" "kit::deps" "kit::arch" "kit::test" "landing::lint" "landing::types" "landing::deps" "landing::arch" "landing::test" "review::lint" "review::types" "review::deps" "review::arch" "review::test" "stages::lint" "stages::types" "stages::deps" "stages::arch" "stages::test" "status::lint" "status::types" "status::deps" "status::arch" "status::test" "transcript::lint" "transcript::types" "transcript::deps" "transcript::arch" "transcript::test" "work::lint" "work::types" "work::deps" "work::arch" "work::test" "size" "tag-check" "arch-scans") check-extra
    uv run --project python python -m gate_runner passed --gate check

# Opt-in release gate (`[tool.blueprint.gate] release-gate = true`): every step over everything before a tag.
[group('gate')]
check-all: beads-lint (steps-all "blueprint" "secrets-all" "js-lint-all" "lint" "typecheck-all" "deps-all" "test-all" "stdlib-shadow" "dep-audit" "arch" "scripts-all" "typescript::lint" "typescript::types" "typescript::deps" "typescript::arch" "typescript::test-all" "typescript::dep-audit" "typescript::build-check" "briefing::lint" "briefing::types" "briefing::deps" "briefing::arch" "briefing::test-all" "compare::lint" "compare::types" "compare::deps" "compare::arch" "compare::test-all" "contract::lint" "contract::types" "contract::deps" "contract::arch" "contract::test-all" "factory::lint" "factory::types" "factory::deps" "factory::arch" "factory::test-all" "feature::lint" "feature::types" "feature::deps" "feature::arch" "feature::test-all" "floor::lint" "floor::types" "floor::deps" "floor::arch" "floor::test-all" "kit::lint" "kit::types" "kit::deps" "kit::arch" "kit::test-all" "landing::lint" "landing::types" "landing::deps" "landing::arch" "landing::test-all" "review::lint" "review::types" "review::deps" "review::arch" "review::test-all" "stages::lint" "stages::types" "stages::deps" "stages::arch" "stages::test-all" "status::lint" "status::types" "status::deps" "status::arch" "status::test-all" "transcript::lint" "transcript::types" "transcript::deps" "transcript::arch" "transcript::test-all" "work::lint" "work::types" "work::deps" "work::arch" "work::test-all" "size-all" "tag-check" "arch-scans") check-extra

# Extension point: a repo defines `check-extra` in its own justfile to run one more thing in the gate (after the steps, before the record).
[private]
check-extra:
    @:

# Notes the working tree as the gate starts, for `check` to record when it passes.
[private]
gate-start: gate-lower
    uv run --project python python -m gate_runner start

[private]
gate-lower:
    uv run --project python blueprint gate lower --repo .

# Every bead still to be started (open or blocked) carries its acceptance criteria. bd's database lives in this clone.
[group('gate')]
[script]
beads-lint:
    [ -d .beads ] || exit 0
    command -v bd >/dev/null || { echo "beads-lint: bd is not installed -- run just tools" >&2; exit 2; }
    # A clone with no (or an uninitialized) database lints 0 beads and exits 0; that is no pass.
    if ! BD_DISABLE_METRICS=1 bd list --limit 1 --json >/dev/null 2>&1; then
        echo "beads-lint: bd's database does not answer in this clone -- run sh .config/blueprint/workspace-init (mise trust is the owner's yes; it then runs bd bootstrap and chmod 700 .beads)" >&2
        exit 1
    fi
    rc=0
    for status in open blocked; do BD_DISABLE_METRICS=1 bd --readonly lint --status "$status" || rc=1; done
    exit "$rc"

# What an agent runs before it reports a branch: the gate's quick steps (blueprint, lint-changed, arch, size, stdlib-shadow, scripts, typecheck, arch-scans) at once, so a rule only the gate shows lands in
# about a minute instead of after the long test step. The same recipes the gate runs, no copy of any check; a pass is recorded like the gate's
# own, so `check` does not run that step again on the same inputs. No gate slot: it is cheap, and a queue behind running gates defeats it.
[group('gate')]
preflight: gate-lower
    uv run --project python python -m gate_runner steps --gate-slots 0 --runner {{ just_executable() }} --invoked-from {{ invocation_directory() }} --label blueprint=repo:blueprint --label secrets=repo:secrets --label js-lint=repo:js-lint --label lint-changed=python:lint-changed --label typecheck=python:typecheck --label deps=python:deps --label test=python:test --label stdlib-shadow=python:stdlib-shadow --label dep-audit=python:dep-audit --label arch=python:arch --label scripts=repo:scripts --label typescript::lint=typescript:typescript::lint --label typescript::types=typescript:typescript::types --label typescript::deps=typescript:typescript::deps --label typescript::arch=typescript:typescript::arch --label typescript::test=typescript:typescript::test --label typescript::dep-audit=typescript:typescript::dep-audit --label typescript::build-check=typescript:typescript::build-check --label briefing::lint=typescript/briefing:briefing::lint --label briefing::types=typescript/briefing:briefing::types --label briefing::deps=typescript/briefing:briefing::deps --label briefing::arch=typescript/briefing:briefing::arch --label briefing::test=typescript/briefing:briefing::test --label compare::lint=typescript/compare:compare::lint --label compare::types=typescript/compare:compare::types --label compare::deps=typescript/compare:compare::deps --label compare::arch=typescript/compare:compare::arch --label compare::test=typescript/compare:compare::test --label contract::lint=typescript/contract:contract::lint --label contract::types=typescript/contract:contract::types --label contract::deps=typescript/contract:contract::deps --label contract::arch=typescript/contract:contract::arch --label contract::test=typescript/contract:contract::test --label factory::lint=typescript/factory:factory::lint --label factory::types=typescript/factory:factory::types --label factory::deps=typescript/factory:factory::deps --label factory::arch=typescript/factory:factory::arch --label factory::test=typescript/factory:factory::test --label feature::lint=typescript/feature:feature::lint --label feature::types=typescript/feature:feature::types --label feature::deps=typescript/feature:feature::deps --label feature::arch=typescript/feature:feature::arch --label feature::test=typescript/feature:feature::test --label floor::lint=typescript/floor:floor::lint --label floor::types=typescript/floor:floor::types --label floor::deps=typescript/floor:floor::deps --label floor::arch=typescript/floor:floor::arch --label floor::test=typescript/floor:floor::test --label kit::lint=typescript/kit:kit::lint --label kit::types=typescript/kit:kit::types --label kit::deps=typescript/kit:kit::deps --label kit::arch=typescript/kit:kit::arch --label kit::test=typescript/kit:kit::test --label landing::lint=typescript/landing:landing::lint --label landing::types=typescript/landing:landing::types --label landing::deps=typescript/landing:landing::deps --label landing::arch=typescript/landing:landing::arch --label landing::test=typescript/landing:landing::test --label review::lint=typescript/review:review::lint --label review::types=typescript/review:review::types --label review::deps=typescript/review:review::deps --label review::arch=typescript/review:review::arch --label review::test=typescript/review:review::test --label stages::lint=typescript/stages:stages::lint --label stages::types=typescript/stages:stages::types --label stages::deps=typescript/stages:stages::deps --label stages::arch=typescript/stages:stages::arch --label stages::test=typescript/stages:stages::test --label status::lint=typescript/status:status::lint --label status::types=typescript/status:status::types --label status::deps=typescript/status:status::deps --label status::arch=typescript/status:status::arch --label status::test=typescript/status:status::test --label transcript::lint=typescript/transcript:transcript::lint --label transcript::types=typescript/transcript:transcript::types --label transcript::deps=typescript/transcript:transcript::deps --label transcript::arch=typescript/transcript:transcript::arch --label transcript::test=typescript/transcript:transcript::test --label work::lint=typescript/work:work::lint --label work::types=typescript/work:work::types --label work::deps=typescript/work:work::deps --label work::arch=typescript/work:work::arch --label work::test=typescript/work:work::test --label size=repo:size --label tag-check=repo:tag-check --label arch-scans=repo:arch-scans --label secrets-all=repo:secrets-all --label js-lint-all=repo:js-lint-all --label lint=python:lint --label typecheck-all=python:typecheck-all --label deps-all=python:deps-all --label test-all=python:test-all --label scripts-all=repo:scripts-all --label typescript::test-all=typescript:typescript::test-all --label briefing::test-all=typescript/briefing:briefing::test-all --label compare::test-all=typescript/compare:compare::test-all --label contract::test-all=typescript/contract:contract::test-all --label factory::test-all=typescript/factory:factory::test-all --label feature::test-all=typescript/feature:feature::test-all --label floor::test-all=typescript/floor:floor::test-all --label kit::test-all=typescript/kit:kit::test-all --label landing::test-all=typescript/landing:landing::test-all --label review::test-all=typescript/review:review::test-all --label stages::test-all=typescript/stages:stages::test-all --label status::test-all=typescript/status:status::test-all --label transcript::test-all=typescript/transcript:transcript::test-all --label work::test-all=typescript/work:work::test-all --label size-all=repo:size-all "blueprint" "lint-changed" "arch" "size" "stdlib-shadow" "scripts" "typecheck" "arch-scans"

# Runs the gate's steps at once (`gate-runner steps`): each into its own log, then one timing line and the log of every step that
# failed. Each name is a recipe, so the gate graph still reads the edges. Budgets, in seconds: GATE_STEP_BUDGET (default 60) per
# step, GATE_BUDGET (default 180) for the whole gate.
[private]
steps +names:
    uv run --project python python -m gate_runner steps --runner {{ just_executable() }} --invoked-from {{ invocation_directory() }} --label blueprint=repo:blueprint --label secrets=repo:secrets --label js-lint=repo:js-lint --label lint-changed=python:lint-changed --label typecheck=python:typecheck --label deps=python:deps --label test=python:test --label stdlib-shadow=python:stdlib-shadow --label dep-audit=python:dep-audit --label arch=python:arch --label scripts=repo:scripts --label typescript::lint=typescript:typescript::lint --label typescript::types=typescript:typescript::types --label typescript::deps=typescript:typescript::deps --label typescript::arch=typescript:typescript::arch --label typescript::test=typescript:typescript::test --label typescript::dep-audit=typescript:typescript::dep-audit --label typescript::build-check=typescript:typescript::build-check --label briefing::lint=typescript/briefing:briefing::lint --label briefing::types=typescript/briefing:briefing::types --label briefing::deps=typescript/briefing:briefing::deps --label briefing::arch=typescript/briefing:briefing::arch --label briefing::test=typescript/briefing:briefing::test --label compare::lint=typescript/compare:compare::lint --label compare::types=typescript/compare:compare::types --label compare::deps=typescript/compare:compare::deps --label compare::arch=typescript/compare:compare::arch --label compare::test=typescript/compare:compare::test --label contract::lint=typescript/contract:contract::lint --label contract::types=typescript/contract:contract::types --label contract::deps=typescript/contract:contract::deps --label contract::arch=typescript/contract:contract::arch --label contract::test=typescript/contract:contract::test --label factory::lint=typescript/factory:factory::lint --label factory::types=typescript/factory:factory::types --label factory::deps=typescript/factory:factory::deps --label factory::arch=typescript/factory:factory::arch --label factory::test=typescript/factory:factory::test --label feature::lint=typescript/feature:feature::lint --label feature::types=typescript/feature:feature::types --label feature::deps=typescript/feature:feature::deps --label feature::arch=typescript/feature:feature::arch --label feature::test=typescript/feature:feature::test --label floor::lint=typescript/floor:floor::lint --label floor::types=typescript/floor:floor::types --label floor::deps=typescript/floor:floor::deps --label floor::arch=typescript/floor:floor::arch --label floor::test=typescript/floor:floor::test --label kit::lint=typescript/kit:kit::lint --label kit::types=typescript/kit:kit::types --label kit::deps=typescript/kit:kit::deps --label kit::arch=typescript/kit:kit::arch --label kit::test=typescript/kit:kit::test --label landing::lint=typescript/landing:landing::lint --label landing::types=typescript/landing:landing::types --label landing::deps=typescript/landing:landing::deps --label landing::arch=typescript/landing:landing::arch --label landing::test=typescript/landing:landing::test --label review::lint=typescript/review:review::lint --label review::types=typescript/review:review::types --label review::deps=typescript/review:review::deps --label review::arch=typescript/review:review::arch --label review::test=typescript/review:review::test --label stages::lint=typescript/stages:stages::lint --label stages::types=typescript/stages:stages::types --label stages::deps=typescript/stages:stages::deps --label stages::arch=typescript/stages:stages::arch --label stages::test=typescript/stages:stages::test --label status::lint=typescript/status:status::lint --label status::types=typescript/status:status::types --label status::deps=typescript/status:status::deps --label status::arch=typescript/status:status::arch --label status::test=typescript/status:status::test --label transcript::lint=typescript/transcript:transcript::lint --label transcript::types=typescript/transcript:transcript::types --label transcript::deps=typescript/transcript:transcript::deps --label transcript::arch=typescript/transcript:transcript::arch --label transcript::test=typescript/transcript:transcript::test --label work::lint=typescript/work:work::lint --label work::types=typescript/work:work::types --label work::deps=typescript/work:work::deps --label work::arch=typescript/work:work::arch --label work::test=typescript/work:work::test --label size=repo:size --label tag-check=repo:tag-check --label arch-scans=repo:arch-scans --label secrets-all=repo:secrets-all --label js-lint-all=repo:js-lint-all --label lint=python:lint --label typecheck-all=python:typecheck-all --label deps-all=python:deps-all --label test-all=python:test-all --label scripts-all=repo:scripts-all --label typescript::test-all=typescript:typescript::test-all --label briefing::test-all=typescript/briefing:briefing::test-all --label compare::test-all=typescript/compare:compare::test-all --label contract::test-all=typescript/contract:contract::test-all --label factory::test-all=typescript/factory:factory::test-all --label feature::test-all=typescript/feature:feature::test-all --label floor::test-all=typescript/floor:floor::test-all --label kit::test-all=typescript/kit:kit::test-all --label landing::test-all=typescript/landing:landing::test-all --label review::test-all=typescript/review:review::test-all --label stages::test-all=typescript/stages:stages::test-all --label status::test-all=typescript/status:status::test-all --label transcript::test-all=typescript/transcript:transcript::test-all --label work::test-all=typescript/work:work::test-all --label size-all=repo:size-all --test-step test --test-step typescript::test --test-step briefing::test --test-step compare::test --test-step contract::test --test-step factory::test --test-step feature::test --test-step floor::test --test-step kit::test --test-step landing::test --test-step review::test --test-step stages::test --test-step status::test --test-step transcript::test --test-step work::test --static-step js-lint --static-step lint-changed --static-step typecheck --static-step typescript::lint --static-step typescript::types --static-step briefing::lint --static-step briefing::types --static-step compare::lint --static-step compare::types --static-step contract::lint --static-step contract::types --static-step factory::lint --static-step factory::types --static-step feature::lint --static-step feature::types --static-step floor::lint --static-step floor::types --static-step kit::lint --static-step kit::types --static-step landing::lint --static-step landing::types --static-step review::lint --static-step review::types --static-step stages::lint --static-step stages::types --static-step status::lint --static-step status::types --static-step transcript::lint --static-step transcript::types --static-step work::lint --static-step work::types {{ names }}

# `steps` for the release gate: every step runs, whatever changed (a step otherwise skips when `.config/gate-inputs.toml` says its inputs did not change).
[private]
steps-all +names:
    GATE_BACKGROUND=1 GATE_TEST_BUDGET=strict uv run --project python python -m gate_runner steps --all --runner {{ just_executable() }} --invoked-from {{ invocation_directory() }} --label blueprint=repo:blueprint --label secrets=repo:secrets --label js-lint=repo:js-lint --label lint-changed=python:lint-changed --label typecheck=python:typecheck --label deps=python:deps --label test=python:test --label stdlib-shadow=python:stdlib-shadow --label dep-audit=python:dep-audit --label arch=python:arch --label scripts=repo:scripts --label typescript::lint=typescript:typescript::lint --label typescript::types=typescript:typescript::types --label typescript::deps=typescript:typescript::deps --label typescript::arch=typescript:typescript::arch --label typescript::test=typescript:typescript::test --label typescript::dep-audit=typescript:typescript::dep-audit --label typescript::build-check=typescript:typescript::build-check --label briefing::lint=typescript/briefing:briefing::lint --label briefing::types=typescript/briefing:briefing::types --label briefing::deps=typescript/briefing:briefing::deps --label briefing::arch=typescript/briefing:briefing::arch --label briefing::test=typescript/briefing:briefing::test --label compare::lint=typescript/compare:compare::lint --label compare::types=typescript/compare:compare::types --label compare::deps=typescript/compare:compare::deps --label compare::arch=typescript/compare:compare::arch --label compare::test=typescript/compare:compare::test --label contract::lint=typescript/contract:contract::lint --label contract::types=typescript/contract:contract::types --label contract::deps=typescript/contract:contract::deps --label contract::arch=typescript/contract:contract::arch --label contract::test=typescript/contract:contract::test --label factory::lint=typescript/factory:factory::lint --label factory::types=typescript/factory:factory::types --label factory::deps=typescript/factory:factory::deps --label factory::arch=typescript/factory:factory::arch --label factory::test=typescript/factory:factory::test --label feature::lint=typescript/feature:feature::lint --label feature::types=typescript/feature:feature::types --label feature::deps=typescript/feature:feature::deps --label feature::arch=typescript/feature:feature::arch --label feature::test=typescript/feature:feature::test --label floor::lint=typescript/floor:floor::lint --label floor::types=typescript/floor:floor::types --label floor::deps=typescript/floor:floor::deps --label floor::arch=typescript/floor:floor::arch --label floor::test=typescript/floor:floor::test --label kit::lint=typescript/kit:kit::lint --label kit::types=typescript/kit:kit::types --label kit::deps=typescript/kit:kit::deps --label kit::arch=typescript/kit:kit::arch --label kit::test=typescript/kit:kit::test --label landing::lint=typescript/landing:landing::lint --label landing::types=typescript/landing:landing::types --label landing::deps=typescript/landing:landing::deps --label landing::arch=typescript/landing:landing::arch --label landing::test=typescript/landing:landing::test --label review::lint=typescript/review:review::lint --label review::types=typescript/review:review::types --label review::deps=typescript/review:review::deps --label review::arch=typescript/review:review::arch --label review::test=typescript/review:review::test --label stages::lint=typescript/stages:stages::lint --label stages::types=typescript/stages:stages::types --label stages::deps=typescript/stages:stages::deps --label stages::arch=typescript/stages:stages::arch --label stages::test=typescript/stages:stages::test --label status::lint=typescript/status:status::lint --label status::types=typescript/status:status::types --label status::deps=typescript/status:status::deps --label status::arch=typescript/status:status::arch --label status::test=typescript/status:status::test --label transcript::lint=typescript/transcript:transcript::lint --label transcript::types=typescript/transcript:transcript::types --label transcript::deps=typescript/transcript:transcript::deps --label transcript::arch=typescript/transcript:transcript::arch --label transcript::test=typescript/transcript:transcript::test --label work::lint=typescript/work:work::lint --label work::types=typescript/work:work::types --label work::deps=typescript/work:work::deps --label work::arch=typescript/work:work::arch --label work::test=typescript/work:work::test --label size=repo:size --label tag-check=repo:tag-check --label arch-scans=repo:arch-scans --label secrets-all=repo:secrets-all --label js-lint-all=repo:js-lint-all --label lint=python:lint --label typecheck-all=python:typecheck-all --label deps-all=python:deps-all --label test-all=python:test-all --label scripts-all=repo:scripts-all --label typescript::test-all=typescript:typescript::test-all --label briefing::test-all=typescript/briefing:briefing::test-all --label compare::test-all=typescript/compare:compare::test-all --label contract::test-all=typescript/contract:contract::test-all --label factory::test-all=typescript/factory:factory::test-all --label feature::test-all=typescript/feature:feature::test-all --label floor::test-all=typescript/floor:floor::test-all --label kit::test-all=typescript/kit:kit::test-all --label landing::test-all=typescript/landing:landing::test-all --label review::test-all=typescript/review:review::test-all --label stages::test-all=typescript/stages:stages::test-all --label status::test-all=typescript/status:status::test-all --label transcript::test-all=typescript/transcript:transcript::test-all --label work::test-all=typescript/work:work::test-all --label size-all=repo:size-all {{ names }}

# The blueprint's gate step, one process: the commit guard (HEAD), the linter preset, the render check, then every per-commit
# checkpoint, one line per one that is not passing. `guard`, `preset` and `render` below are the same checks one at a time.
[group('gate')]
blueprint:
    uv run --project python blueprint gate blueprint --repo .

# Secrets in the code this branch changed: gitleaks (pinned in .config/mise.toml) over the commits since the upstream merge-base plus the staged,
# unstaged and untracked work. The commit hook scans only the index and a hook can be skipped; this is the enforcement.
[group('gate')]
secrets:
    uv run --project python python -m blueprint.secret_scan range

# The same over all history: for a release gate, never per commit.
[group('gate')]
secrets-all:
    uv run --project python python -m blueprint.secret_scan full

# The commit guard as a gate, not only a hook: a hook is per-clone and silently disabled by anything that claims core.hooksPath.
# Reads HEAD (an uncommitted local override is the supported co-development workflow). Exit 2 means it could not run: never a pass.
[group('gate')]
guard:
    uv run --project python blueprint gate guard --committed

# The linter preset: fails on a difference from the blueprint's snapshot that the repo has not declared in [tool.shelf-preset].
[group('gate')]
preset:
    uv run --project python blueprint gate preset --repo .

# This base and the stack parts equal what `blueprint gate render` writes now, and the justfile imports them.
[group('gate')]
render:
    uv run --project python blueprint gate render --repo . --check

# What this machine has against what the repo pins: the version of every pinned tool, then one line per missing piece. One short command in place of probing
# PATH tool by tool (shelf-49i). Exit 1 when anything is missing; the fix for a missing pin is `just tools`.
[group('gate')]
[script]
doctor:
    set +e
    rc=0
    for cmd in git just uv mise; do command -v "$cmd" >/dev/null || { echo "missing: $cmd is not on PATH"; rc=1; }; done
    command -v mise >/dev/null || exit 1
    export MISE_IGNORED_CONFIG_PATHS="$HOME/.config/mise" MISE_SYSTEM_CONFIG_FILE=/nonexistent/mise/config.toml
    mise ls --current
    missing=$(mise ls --missing)
    [ -z "$missing" ] || { echo "missing pinned tools (run just tools):"; echo "$missing"; rc=1; }
    exit "$rc"

# The pinned tools (.config/mise.toml, locked by .config/mise.lock). The user's and the machine's configs are left out: their unlocked tools would make `--locked` refuse.
tools:
    mise trust --yes .
    MISE_IGNORED_CONFIG_PATHS="$HOME/.config/mise" MISE_SYSTEM_CONFIG_FILE=/nonexistent/mise/config.toml mise install --locked
    cd typescript && pnpm install --frozen-lockfile

# The beads backlog as a live local web page (blueprint's tasks board): just tasks starts it once and opens the browser, just tasks-stop stops it.
# The board binds its own port: a number stable per worktree path, or the next free one when taken (never a fixed one), so worktrees do not collide.
# Needs bd on PATH; a worktree reaches the main checkout's database through BEADS_DIR. Pid in .cache/tasks-board.pid, url in .cache/tasks-board.url, log in .cache/tasks-board.log.
[group('tasks')]
[script]
tasks:
    mkdir -p .cache
    if [ -f .cache/tasks-board.pid ] && kill -0 "$(cat .cache/tasks-board.pid)" 2>/dev/null; then
        echo "tasks board already running"
    else
        rm -f .cache/tasks-board.url
        nohup uv run --project python python -I -m blueprint.tasks_board > .cache/tasks-board.log 2>&1 &
        for _ in $(seq 1 100); do [ -s .cache/tasks-board.url ] && break; sleep 0.1; done
    fi
    [ -s .cache/tasks-board.url ] || { echo "tasks board did not start, see .cache/tasks-board.log"; exit 1; }
    url="$(cat .cache/tasks-board.url)"
    echo "$url"
    open "$url" 2>/dev/null || xdg-open "$url" 2>/dev/null || true

# Stops the tasks board that tasks started in this worktree.
[group('tasks')]
[script]
tasks-stop:
    if [ -f .cache/tasks-board.pid ]; then kill "$(cat .cache/tasks-board.pid)" 2>/dev/null || true; rm -f .cache/tasks-board.pid .cache/tasks-board.url; echo stopped; else echo "not running"; fi
