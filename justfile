mod ui 'typescript/mod.just'

import '.config/blueprint/node.just'

import '.config/blueprint/js.just'
import '.config/blueprint/shell.just'

import '.config/blueprint/guards.just'

# Definition of Done: `just check` green over the WHOLE repo -- no carve-outs.
# "Pre-existing drift" / "unrelated file" never satisfies Done. (Inherited from a2kay AGENTS.md §1.)
#
# This is the reference toolchain every consumer of the shelf inherits (ADR 0004). The runner is
# just (ADR 0023): pinned per repo as the `rust-just` dev dependency, run as `uv run --project python just <recipe>`.
#
# The gate's common recipes are the blueprint's, rendered into .config/blueprint/ (ADR 0029): `uv run --project python blueprint gate render` rewrites them and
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
    uv run --project python python -m any_knowledge check

# Every package version on origin/main has its `<name>-v<version>` tag (2026-11-09: anyllm 0.8.0 was merged and never tagged, so a consumer
# could not pin it). A release is bump, merge, tag, so the next gate after an untagged merge is the one that stops. Offline it reads local tags.
[group('gate')]
tag-check:
    python3 -I python/tools/tag_check/tag_check.py

# After merging a package release: tag every untagged package version on the commit that introduced it (never pushes; prints the push).
tag-package *args:
    python3 -I python/tools/tag_package/tag_package.py {{ args }}

# Release blueprint X.Y.Z and the packages its gate runs: bumps, one commit, every guard on it, then local tags; never pushes. `--dry-run` prints
# the plan. Runbook: docs/runbooks/release-blueprint.md.
release-blueprint *args:
    uv run --project python python -I python/tools/release_blueprint/release_train.py {{ args }}

consumer-preview *args:
    python3 -I python/tools/consumer_replay/consumer_replay.py --preview {{ args }}

# Merge branches (agent work) one at a time into an integration branch, stop at a conflict naming its files, then run the preflight: private-name
# collisions and size overruns show in about a minute, not after the long gate. Never resolves, never pushes. Needs a clean tree and a branch.
integrate *branches:
    python3 -I python/tools/integrate/integrate.py {{ branches }}

# The git worktrees of this repo: branch, merged into origin/main, clean, a live process inside, age. `just worktrees prune` lists what it would
# remove (merged, clean, unused, a day old); `just worktrees prune --approve DIGEST` removes exactly that list. Never the main or current one.
worktrees *args:
    python3 -I python/tools/worktrees/worktrees.py {{ args }}

# Newer releases of every pinned dev tool, pre-releases included (constitution Article XI). Network; not part of `check`.
version-watch *args:
    uv run --project python python python/tools/version_watch/version_watch.py {{ args }}

# Advertised tool floors more than one minor behind the latest PyPI release, to .cache/stale-pins.md. Network; not part of check.
stale-pins *args:
    uv run --project python python python/tools/stale_pins/stale_pins.py {{ args }}

# Per consumer repo: blueprint pin lag, exceptions, CI left over (constitution Article XI). Files only; not part of `check`.
fleet-report *args:
    uv run --project python python python/tools/fleet_report/fleet_report.py {{ args }}

test-impact package target:
    uv run --project python python -m test_reach impact {{ quote(package) }} {{ quote(target) }}

# The real-launch browser gate (any-browser), deselected from the default `test`.
# Launches each real engine against a local JS page and asserts a render. Run
# this with SHELF_REQUIRE_BROWSER=1 (after installing Chromium: `patchright
# install --with-deps chromium`), where a non-launching engine is a hard FAILURE
# rather than a skip -- the one environment obligated to prove the browser starts.
# The trailing `-m browser` overrides the pyproject `-m "not browser"` default.
test-browser:
    uv run --project python pytest $(uv run --project python python -c 'from pathlib import Path; from gate_runner_python.graph import member_dirs; print(member_dirs(Path.cwd())["any-browser"] + "/tests")') -m browser -p no:cacheprovider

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
    uv run --project python python python/tools/catalog/catalog.py

# The whole-repo rule scans (python/tools/scan_rules): what once ran as pytest tests walking the tree, now one pass beside the import graph.
# A repo-own step: the rendered `arch` recipe is the blueprint's, so the scans ride their own name and their inputs are declared in .config/gate-inputs.toml.
[group('gate')]
[working-directory('python')]
arch-scans:
    uv run python -m tools.scan_rules.scan_rules
