# Shared-base pilots: ruff base (`.8`), thin root justfile (`.9`)

Measured 2026-12-19 on shelf (main 716abb3b). Both stay inside shelf; ADR 0004 and 0029 are untouched (`.16` is the owner's). Nothing here changes what a consumer copies.

## What shipped (no owner decision needed)

`ruff_rules` (the reader behind `stack.python-uv.ruff-rules-kept`) now follows ruff's `extend` chain, merged as ruff merges it: `select` and `ignore` replaced by the child-most config that sets them, `extend-select` and `extend-ignore` added across the chain. Before, a repo whose lint config lived in a shared base read as "no lint config" or as the child alone, so a weakened rule in the base, or an `extend-ignore` in the child, went unjudged. Tests: `packages/blueprint/tests/test_ruff_inherited_rules.py` (extends-only repo passes; child `extend-ignore` caught; base weakened caught; child `select` replaces; `extend-select` adds). The reader's swallowed-exception row is gone (it uses `Context.toml`).

## `.8` ruff base

| | now | with a packaged base |
|---|---|---|
| ruff lines in the consumer's pyproject | 163 | about 71 (the delta: cache-dir, extend-exclude, banned-api, per-file-ignores, format exclude) plus 1 `extend` line |
| generic lines moved out | 0 | about 92 (select, ignore, mccabe, builtins, type-checking, target, line-length) |
| tracked files | 0 extra | +1 (a materialized base) or +0 (gitignored, see below) |

Blocker: ruff's `extend` takes a file path, not a package. Three ways to give it one:
- Tracked copy (`ruff-base.toml`): fewer lines, one more file, and it is the copy model again (drift, upgrade writes it). Fails "far fewer files".
- Path into `.venv/lib/python3.12/site-packages/blueprint/data/...`: no extra file, but the path carries the Python minor, and ruff (IDE, prek) fails before `uv sync`.
- Gitignored materialization (`.cache/blueprint/ruff-base.toml` written by workspace-init or `just tools`): same pre-sync failure; a fresh clone's editor shows lint errors until bootstrap.

Verdict: DROP the packaged base as a footprint cut (saves about 92 lines, adds or fragilizes a file, no file removed). ADOPT the inherited-rules judge (done), so the day a repo extends a base, blueprint still judges the real rule set.

## 7 identical agent docs

Already rendered from one source (any-knowledge templates, filled from `[agents]`). Consumer carries: shelf 10 files, 345 lines in `docs/agents/`, plus `.codex/` 2 files, 53 lines. Cross-repo identity could not be re-measured here (a2kay's tree has moved); the bead's figure (7 files, 450 lines per repo) stands unverified.

Removing the copies means AGENTS.md links something other than a file (a `blueprint docs <name>` verb, or a path into the package). That changes the agent navigation contract and what a consumer carries, so no pilot was written.

Verdict: HOLD on the owner decision below. Without it the render keeps a consumer correct and the cost is lines, not drift.

## `.9` thin root justfile

| tracked, shelf | files | lines |
|---|---|---|
| `justfile` (authored) | 1 | 99 |
| `.config/blueprint/` rendered: base.just, python.just, guards.just | 3 | 259 |
| step-inputs.toml, workspace-init (rendered) | 2 | 132 |

Packaged backing would remove up to the 3 `.just` files (259 lines, 13976 bytes). `import` takes a filesystem path, so the same three options as above apply. Extra constraints: `just` runs before the tools exist (`just tools` is the bootstrap's second step), and blueprint's `gate.one-command` reads the graph from `just --dump`, which needs every import resolved. No pilot written: the trial's acceptance (identical gate steps on three scratch clones) needs the path question answered first.

Verdict: DROP the trial on the current model. Revisit only if the owner picks gitignored materialization (decision 1).

## Owner decisions (all roll into `.16`)

1. May a consumer depend on a gitignored, bootstrap-written resource (ruff base, `.just` files), accepting lint and `just` errors in a fresh clone before bootstrap? Everything else follows from this.
2. Do agent docs move from tracked files to a package-served verb (`blueprint docs <name>`), changing the AGENTS.md links?
