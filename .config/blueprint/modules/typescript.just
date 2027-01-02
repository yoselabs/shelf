# rendered by `blueprint gate render` sha256=90baedcdd088e797: never edit
# Rendered by `blueprint gate render` -- never edit. The body of the `typescript` module: `typescript/mod.just` imports it and holds the
# repo's own recipes for the folder (a recipe of the same name there replaces one here only through a declared override).
# The node stack: each step runs the tool whose config the folder commits (Biome, tsc, knip, dependency-cruiser,
# vitest), after one locked install. A module recipe runs in its folder.

set script-interpreter := ['bash', '-euo', 'pipefail']

# The node packages from the frozen lockfile. The gate starts every step at once and each needs them, so the first
# caller takes a lock (mkdir is atomic; macOS has no flock) holding its pid and the rest wait for it. "Installed" is a stamp keyed on
# the lockfile, written only after the install succeeds: a half-filled or crashed install is run again. A lock whose
# owner is dead is reclaimed; a wait longer than BLUEPRINT_INSTALL_WAIT seconds (default 600) fails naming the lock and its holder;
# after BLUEPRINT_INSTALL_NOTICE seconds (default 10) it says it waits.
[private]
[script]
install:
    node_install() (
        name=$1
        root="$PWD"
        node_stamp=node_modules/.blueprint-install
        key() { { cat pnpm-lock.yaml package.json pnpm-workspace.yaml briefing/package.json compare/package.json contract/package.json factory/package.json feature/package.json floor/package.json kit/package.json landing/package.json review/package.json stages/package.json status/package.json transcript/package.json work/package.json 2>/dev/null || true; } | cksum; }
        up_to_date() { [ -f "$node_stamp" ] && [ "$(cat "$node_stamp")" = "$(key)" ]; }
        if up_to_date; then exit 0; fi
        if git_dir=$(git rev-parse --absolute-git-dir 2>/dev/null); then
            lock_root="$git_dir/blueprint-node-install/$(git rev-parse --show-prefix)"
        else
            folder_key=$(printf '%s\n' "$root" | cksum | cut -d ' ' -f 1)
            lock_root="${TMPDIR:-/tmp}/blueprint-node-install-$(id -u)/$folder_key"
        fi
        mkdir -p "$lock_root"
        lock="${lock_root%/}/lock"
        limit="${BLUEPRINT_INSTALL_WAIT:-600}"
        waited=0
        until mkdir "$lock" 2>/dev/null; do
            holder="$(cat "$lock/pid" 2>/dev/null || true)"
            if [ -n "$holder" ] && ! kill -0 "$holder" 2>/dev/null && mkdir "$lock.reclaim" 2>/dev/null; then
                # One reclaimer at a time, and the holder read again: a second waiter must not delete the lock the first just took.
                if [ "$(cat "$lock/pid" 2>/dev/null || true)" = "$holder" ]; then
                    echo "$name: reclaiming $lock, its holder pid $holder is dead" >&2
                    rm -rf "$lock"
                fi
                rmdir "$lock.reclaim"
                continue
            fi
            if [ "$waited" -ge "$limit" ]; then
                echo "$name: waited ${limit}s for $lock, held by pid ${holder:-unknown}; delete it if no install runs" >&2
                exit 1
            fi
            if [ "$waited" -eq "${BLUEPRINT_INSTALL_NOTICE:-10}" ]; then
                echo "$name: waiting for $lock, held by pid ${holder:-unknown}; fails after ${limit}s" >&2
            fi
            waited=$((waited + 1))
            sleep 1
        done
        trap 'rm -rf "$lock"' EXIT
        echo "$$" > "$lock/pid"
        if up_to_date; then exit 0; fi
        rm -f "$node_stamp"
        want="$(key)"
        pnpm install --frozen-lockfile || exit $?
        mkdir -p node_modules && echo "$want" > "$node_stamp.tmp" && mv "$node_stamp.tmp" "$node_stamp"
    )
    node_install install

# Biome over the folder, the floor's rules and versions, the comment ban; findings frozen per rule and file only shrink.
[group('gate')]
lint: install
    uv run --project ../python python -I -m blueprint gate folder-lint --repo ..

# tsc over the folder, nothing emitted; findings frozen per code and file only shrink.
[group('gate')]
types: install
    uv run --project ../python python -I -m blueprint gate folder-types --repo ..

# knip: no unused or unlisted dependency, no unused export.
[group('gate')]
deps: install
    uv run --project ../python python -I -m blueprint gate folder-deps --repo ..

# dependency-cruiser: the layering rules of the folder's config.
[group('gate')]
arch: install
    uv run --project ../python python -I -m blueprint gate folder-arch --repo ..

# vitest, headless, run once: the test files the change reaches (`vitest related`, no coverage), every one when it cannot tell.
[group('gate')]
test: install
    uv run --project ../python python -I -m blueprint.node_test --coverage

# The release gate's `test`: every vitest file, with the coverage floor.
[group('gate')]
test-all: install
    GATE_BACKGROUND=1 uv run --project ../python python -I -m blueprint.node_test --coverage --all

# No locked dependency has a known vulnerability at or above the floor, except those .config/dep-audit/node.toml allows.
[group('gate')]
dep-audit:
    uv run --project ../python python -I -m blueprint.node_audit --repo ..

# vite build: the app, into the folder the Vite config names (the developer's recipe when the build is committed).
[group('gate')]
build: install
    pnpm exec vite build

# Rebuild into a temp folder and diff it against the committed build folder: a stale build fails the gate, not a deploy.
[group('gate')]
[script]
build-check: install
    built="$(mktemp -d)"
    trap 'rm -rf "$built"' EXIT
    pnpm exec vite build --outDir "$built" --emptyOutDir --logLevel error
    diff -r "$built" '../python/factory-ui/src/factory_ui/page' >/dev/null || { echo "build-check: stale build -- run just typescript::build" >&2; exit 1; }
