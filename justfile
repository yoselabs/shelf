import '.config/blueprint/guards.just'

# Definition of Done: `just check` green over the WHOLE repo -- no carve-outs.
# "Pre-existing drift" / "unrelated file" never satisfies Done. (Inherited from a2kay AGENTS.md §1.)
#
# This is the reference toolchain every consumer of the shelf inherits (ADR 0004). The runner is
# just (ADR 0023): pinned per repo as the `rust-just` dev dependency, run as `uv run just <recipe>`.
#
# The gate's common recipes are the blueprint's, rendered into .config/blueprint/ (ADR 0029): `uv run blueprint gate render` rewrites them and
# `just render` fails on any difference. This file keeps only what is the shelf's own, and redefines none of the rendered recipes
# (gate.recipe-shadowing): paths and extra steps are data in pyproject.toml `[tool.blueprint.gate]`. Consumers keep the same shape.
#
# No backticks anywhere in this file: `just --dry-run` evaluates them, and blueprint's
# gate.one-command dry-runs `check` and reads this graph from `just --dump --dump-format json`.
# Anything that needs a command's output lives inside a shebang recipe.

set shell := ["bash", "-euo", "pipefail", "-c"]
set allow-duplicate-recipes

import '.config/blueprint/base.just'
import '.config/blueprint/python.just'

# The decision records are the shelf's own to keep (any-knowledge); blueprint does not check them. Runs after the steps, before the record.
[private]
check-extra: adr-check

[group('gate')]
adr-check:
    uv run python -m any_knowledge check

# Every tracked shell script passes shellcheck (pinned in .config/mise.toml), at its default severity. The name is the
# blueprint's for this step in every repo (stack/shell).
[arg('scope', pattern='changed|all')]
[group('gate')]
[script]
scripts scope="changed":
    command -v shellcheck >/dev/null || { echo "scripts: shellcheck is not installed -- run just tools" >&2; exit 2; }
    list=$(mktemp); trap 'rm -f "$list"' EXIT
    uv run python -m gate_runner changed --scope '{{ scope }}' --config .shellcheckrc '*.sh' > "$list"
    [ -s "$list" ] || { echo "skipped scripts: no shell script changed"; exit 0; }
    xargs -0 shellcheck < "$list"

# Every package version on origin/main has its `<name>-v<version>` tag (2026-11-09: anyllm 0.8.0 was merged and never tagged, so a consumer
# could not pin it). A release is bump, merge, tag, so the next gate after an untagged merge is the one that stops. Offline it reads local tags.
# The release gate's form of `scripts`: every tracked shell script, not only the changed ones.
[group('gate')]
scripts-all: (scripts "all")

[group('gate')]
tag-check:
    python3 -I tools/tag_check/tag_check.py

# Newer releases of every pinned dev tool, pre-releases included (constitution Article XI). Network; not part of `check`.
version-watch *args:
    uv run python tools/version_watch/version_watch.py {{ args }}

# Advertised tool floors more than one minor behind the latest PyPI release, to .cache/stale-pins.md. Network; not part of check.
stale-pins *args:
    uv run python tools/stale_pins/stale_pins.py {{ args }}

# The beads roadmap as a live local web page (tools/roadmap): starts the server once, opens the browser. Pid in .cache/roadmap.pid.
[script('bash')]
tasks:
    mkdir -p .cache
    if [ -f .cache/roadmap.pid ] && kill -0 "$(cat .cache/roadmap.pid)" 2>/dev/null; then
        echo "roadmap already running"
    else
        nohup python3 -I tools/roadmap/roadmap.py --port 3100 > .cache/roadmap.log 2>&1 &
        sleep 1
    fi
    open http://127.0.0.1:3100

# Stops the roadmap server started by tasks.
[script('bash')]
tasks-stop:
    if [ -f .cache/roadmap.pid ]; then kill "$(cat .cache/roadmap.pid)" 2>/dev/null || true; rm -f .cache/roadmap.pid; echo stopped; else echo "not running"; fi

# Per consumer repo: blueprint pin lag, exceptions, CI left over (constitution Article XI). Files only; not part of `check`.
fleet-report *args:
    uv run python tools/fleet_report/fleet_report.py {{ args }}

# The real-launch browser gate (any-browser), deselected from the default `test`.
# Launches each real engine against a local JS page and asserts a render. Run
# this with SHELF_REQUIRE_BROWSER=1 (after installing Chromium: `patchright
# install --with-deps chromium`), where a non-launching engine is a hard FAILURE
# rather than a skip -- the one environment obligated to prove the browser starts.
# The trailing `-m browser` overrides the pyproject `-m "not browser"` default.
test-browser:
    uv run pytest packages/any-browser/tests -m browser -p no:cacheprovider

# The skills' eval cases (evals/<skill>/<case>/), with `claude plugin eval`. Not in `check`: live
# runs cost money. Run from a copy without .venv and .git: plugin eval refuses a plugin dir of
# more than 20000 entries. Extra flags pass through: `just eval --case 'audit-*'`.
[script]
eval *args:
    set +e
    d=$(mktemp -d)
    rsync -a --exclude .venv --exclude .git --exclude __pycache__ --exclude '.*_cache' --exclude .hypothesis \
        --exclude .beads --exclude evals/results --exclude .worktrees --exclude .claude/worktrees ./ "$d/" && \
    ( cd "$d" && claude plugin eval . --trust-plugin --scaffold --allow-tools Bash Write Edit --max-cost-usd 20 {{ args }} )
    rc=$?
    mkdir -p evals/results && cp -R "$d/evals/results/." evals/results/ 2>/dev/null
    rm -rf "$d"
    exit $rc

# regenerate the derived ontology indexes (catalog/ledger/use-cases READMEs).
# The files are truth; the READMEs are projected (constitution I). A freshness
# test in `just test` fails if they drift.
catalog:
    uv run python tools/catalog/catalog.py
