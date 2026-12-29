# rendered by `blueprint gate render` sha256=2556f74cece21990: never edit
# Rendered by `blueprint gate render` -- never edit; a recipe of the same name in the repo's justfile replaces it only through a declared override (gate.recipe-shadowing).
# The python+uv stack: its linter (ruff and codespell), type, dependency and test steps.

# Caches live in .cache/ (ADR 0035): ruff and coverage by pyproject.toml settings (audit row layout.root-files-in-config), the two below by environment.
export HYPOTHESIS_STORAGE_DIRECTORY := justfile_directory() / ".cache/hypothesis"

# Paths and extra steps are data in pyproject.toml `[tool.blueprint.gate]` (blueprint gate --help): a repo defines no recipe of its own.
[group('gate')]
[working-directory('python')]
lint:
    GATE_INVOKED_FROM="${GATE_INVOKED_FROM:-{{ invocation_directory() }}}" uv run blueprint gate lint

# `lint` (ruff, then codespell) over the files changed against the base (gate-runner changed), for `check`; `lint` itself is the whole repo.
[group('gate')]
[working-directory('python')]
lint-changed:
    GATE_INVOKED_FROM="${GATE_INVOKED_FROM:-{{ invocation_directory() }}}" uv run blueprint gate lint --changed

[working-directory('python')]
format:
    GATE_INVOKED_FROM="${GATE_INVOKED_FROM:-{{ invocation_directory() }}}" uv run blueprint gate format

# Once after a worker finishes, before the gate: ruff's safe fixes and the formatter over the files changed against the base only, then one line per file
# it touched. Never the whole tree (format is that); the gate stays a check.
[group('gate')]
[working-directory('python')]
fix:
    uv run blueprint gate fix

# A type warning fails the build (pyrefly's config). No slow rot. Every Python file is named to pyrefly under the stack's one config, so
# no folder is skipped. In a workspace only the packages the change reaches are read, and the files outside them (`blueprint gate typecheck`).
[arg('scope', pattern='changed|all')]
[group('gate')]
[working-directory('python')]
typecheck scope="changed":
    GATE_INVOKED_FROM="${GATE_INVOKED_FROM:-{{ invocation_directory() }}}" uv run blueprint gate typecheck --scope '{{ scope }}'

# The release gate's form of `typecheck`: the whole project, not only the packages the change reaches.
[group('gate')]
typecheck-all: (typecheck "all")

# Typos in code, docstrings and docs (`lint` runs this too; here it is alone).
[group('gate')]
[working-directory('python')]
spell:
    uv run blueprint gate spell

# `spell` alone over the files changed against the base (`lint-changed` runs it too).
[group('gate')]
[working-directory('python')]
spell-changed:
    uv run blueprint gate spell --changed

# Dependency hygiene: the lockfile matches pyproject, then unused, missing and transitive (deptry), once per package in a workspace. A
# package is checked when the change reaches it: its own files, a package it depends on (a dependency's modules and requirements decide what
# deptry calls missing or transitive), or the lock read per package (`gate_runner_python packages`); where that adapter is absent, every package.
[arg('scope', pattern='changed|all')]
[group('gate')]
[script]
[working-directory('python')]
deps scope="changed":
    export GATE_INVOKED_FROM="${GATE_INVOKED_FROM:-{{ invocation_directory() }}}"
    env -u UV_FROZEN uv lock --check
    member=$(uv run python -c 'import os; from pathlib import Path; from blueprint.gate_member import selected; print(selected(Path.cwd(), os.environ) or "")')
    every=$(uv run python -c 'from pathlib import Path; from blueprint.projects import python_members; print("\n".join(python_members(Path.cwd()).values()))')
    if [ -n "$every" ]; then
        names=$(printf '%s\n' "$every" | sed 's|.*/||')
        if [ "{{ scope }}" != all ] && [ -n "$member" ]; then reached=${member##*/}; elif [ "{{ scope }}" = all ]; then reached=$names; else reached=$(uv run python -m gate_runner_python packages 2>/dev/null) || reached=$names; fi
        reached=$(printf '%s\n' "$reached" | tr '\n' ' ')
        pkgs=$(printf '%s\n' "$every" | while IFS= read -r p; do case " $reached " in *" ${p##*/} "*) printf '%s\n' "$p" ;; esac; done)
        [ -n "$pkgs" ] || { echo "skipped deps: no package reached"; exit 0; }
        echo "gate-note: $(printf '%s\n' "$pkgs" | wc -w | tr -d ' ')/$(printf '%s\n' "$every" | wc -w | tr -d ' ') packages"
        # The inner bash's own variables are escaped here: they expand there, once per package.
        # One `uv run` for the whole fan-out: the project environment is resolved once, not once per package (about 0.2 CPU s each).
        one="p={}; imp=\$(ls \"\$p/src\"); out=\$(cd \"\$p\" && blueprint gate run-tool deptry -- . --known-first-party \"\$imp\" 2>&1) || { printf -- '-- deptry %s\\n%s\\n' \"\$p\" \"\$out\"; exit 1; }"
        printf '%s\n' "$pkgs" | tr '\n' '\0' | uv run xargs -0 -P "$(getconf _NPROCESSORS_ONLN)" -I{} bash -c "$one"
    else
        uv run blueprint gate run-tool deptry -- .
    fi

# The release gate's form of `deps`: every package, not only the ones the change reaches.
[group('gate')]
deps-all: (deps "all")

# No tracked `*.py` file or package folder is named like a standard library module where a script run puts it first on sys.path (a
# `queue.py` in scripts/ broke 729 jobs: `module 'queue' has no attribute 'SimpleQueue'`). The repo's reasoned exceptions, each with its
# reason and optionally an `until` date: .config/stdlib-shadow/allow.toml. It scans the whole repo, the Python folder or not.
[group('gate')]
[working-directory('python')]
stdlib-shadow:
    uv run python -I -m blueprint.stdlib_shadow --repo {{ justfile_directory() }}

# No locked dependency has a known vulnerability, except those .config/dep-audit/exceptions.toml allows until a date (each with a reason
# and an `until`; one no longer reported fails too). `check` runs it when uv.lock or a pyproject.toml changed; `check-all` always. Needs
# the network: offline it says so and passes without recording the tree. pip-audit is a dev dependency (`uv add --dev pip-audit`).
[group('gate')]
[working-directory('python')]
dep-audit:
    uv run python -I -m blueprint.dep_audit

# The tests the change reaches, through gate-runner (`blueprint gate test`): suites that already passed on this input are skipped, the rest
# queue for one test slot. Declared test units combine cached coverage before enforcing their whole-repo floor. With
# `[tool.blueprint.test] marks = "not slow"` a suite's `slow` tests run in a second pass, only when that suite's key changed since they last
# passed (a docs-only change runs none). Arguments go to pytest: `just test -m slow`, `just test -k name`.
# A run with arguments is an override: it writes no receipt, so a later plain run cannot skip a unit this one never ran in full.
[group('gate')]
[positional-arguments]
[working-directory('python')]
test *args:
    GATE_INVOKED_FROM="${GATE_INVOKED_FROM:-{{ invocation_directory() }}}" uv run blueprint gate test -- "$@"

# `test` over every suite and every mark, receipts ignored (the release gate's test step): the same runner, plan and test slot. A coverage
# floor applies only when the repo declares one (`[tool.blueprint.test] floor`, else `[tool.coverage.report] fail_under`); a whole-repo
# measure cannot ride on a partial run, so with arguments (`just test-all -m slow`) the floor is off.
[group('gate')]
[positional-arguments]
[working-directory('python')]
test-all *args:
    GATE_INVOKED_FROM="${GATE_INVOKED_FROM:-{{ invocation_directory() }}}" GATE_BACKGROUND=1 GATE_TEST_BUDGET=strict uv run blueprint gate test-all -- "$@"

# Coverage report only (human view).
[working-directory('python')]
cov:
    uv run pytest --cov --cov-report=term-missing

[working-directory('python')]
sync:
    uv sync

# The import graph against the contracts in [tool.importlinter] (pyproject.toml) or `.importlinter`. A violation prints the importing line. Then no two modules may import each other.
# Rendered only when the repo declares contracts: the node twin of this slot is `arch` in the node folder's module (dependency-cruiser).
[group('gate')]
[working-directory('python')]
arch:
    uv run lint-imports --cache-dir {{ justfile_directory() }}/.cache/import_linter
    uv run blueprint gate cycles
