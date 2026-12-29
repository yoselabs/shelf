# Consuming the shelf — what a consumer is

The **canonical description** of what it means for a project to consume the shelf: a git+tag
dependency, a commit guard, a resolver block that reaches the full loop, and (for python+uv
projects) the linter reference. The full agent behaviour lives in one place —
[`agent-loop.md`](agent-loop.md) — and matures there; what follows explains each piece and why it
exists.

**To onboard a project, run bare `uv run blueprint`, then `uv run blueprint apply --approve DIGEST`** in its root (a dev dependency pinned by git tag; no shelf clone). It detects the
stack, audits, then writes only what is missing: the justfile parts, the linter preset tables, the
stack's recipe files, and the hook config with `prek install` (`no-hooks = true` under `[settings]` in `.config/blueprint.toml` skips both). It never overwrites a file you have, and ends with
the rows it could not set up. It also writes `.config/mise.toml` (the tools the repo runs, at the versions found on PATH) and runs `mise lock`. Beads is opt-in: `[settings] beads = true` in `.config/blueprint.toml` makes `apply` run `bd init --skip-hooks` (see `runbooks/adopt-beads.md`). Not done by `apply`: the shelf git+tag dependencies of §1 (it points at
the catalog) and the resolver block of §3; bare `blueprint` lists what is still missing. This file stays the reference
for *what* each piece is and *why*. `docs/runbooks/onboard-a-consumer.md` covers the broader adoption sweep.

## 1. Depend on the shelf (git + tag — distributable, never a local path)

```toml
# <project>/pyproject.toml  →  [tool.uv.sources]
any-llm = { git = "https://github.com/yoselabs/shelf", subdirectory = "packages/any-llm", tag = "anyllm-v0.1.0" }
```

`uv.lock` pins the commit, so the project clones + builds anywhere. Never commit a local `{ path = … }`
source — it ties the project to one filesystem. (For local co-development of shelf + a consumer, use an
*uncommitted* override; see [`agent-loop.md`](agent-loop.md) §6.)

## 2. The commit guard — enforced by `just check`, accelerated by a hook

The shelf ships a guard that **refuses a local `path=`/editable shelf source**, so a co-development
override can never leak into a commit and break another checkout.

**Enforcement is the `guard` target in `just check`** (copied with the rest of the preset, §4). It
reads `HEAD` — committed content — so it holds on any clone, with no hooks, no onboarding, and
nothing installed. That matters because the alternative does not hold: a git hook is per-clone and
**any tool that claims `core.hooksPath` silently disables it** — beads, husky, and lefthook all do,
and the hook file keeps existing and looking installed while git never runs it. That happened in the
shelf's own repo and went unnoticed. Do not rely on a hook as the enforcement point.

Note what the gate does *not* read: your working tree. An **uncommitted** local override is the
supported co-development workflow (§1) and stays legitimate.

**The hooks are prek's** (blueprint's hook recipe, `research/hooks-and-beads.md` in the blueprint
change). `blueprint apply` writes `.config/pre-commit-config.yaml` and runs `prek install -c .config/pre-commit-config.yaml` (prek finds no config in `.config/` by itself; every existing clone re-runs that command once after the file moves):

| entry | stage | what it does |
|---|---|---|
| bd's five events (`bd hooks run <event>`) | each git event | beads' own hook work; bd never installs hooks itself (`bd init --skip-hooks`) |
| `blueprint-hook` (`uv run --frozen blueprint gate hook`) | pre-commit | one process over the staged files: secret scan, the local-shelf-source guard, preset drift (when `pyproject.toml` is staged), `ruff check` and `ruff format --check` |
| `just check` | pre-push | the whole gate before code leaves the machine |

Print the recipe with `uv run blueprint recipe hooks`. A consumer recipe runs the pinned engine (`uv run blueprint ...`), never a shelf clone: `gate.recipe-calls` (ADR 0033).
Both are the same trade the guard makes: the hook is fast feedback, `just check` is the enforcement.

Idempotent. It asks git where hooks live (`git rev-parse --git-path hooks`, which honors
`core.hooksPath`) rather than assuming `.git/hooks`, then **proves the guard blocks** by running it
against a throwaway index before reporting success. Three outcomes, deliberately distinct:

| exit | meaning |
|:--:|---|
| `0` | installed **and verified live** — it refused a probe |
| `1` | refused (a foreign hook owns the slot, and the message names which tool and its extension point), or written but **not live** |
| `2` | **could not verify** — e.g. no shelf clone found, so the hook's fail-open branch is active. Never treat this as installed. |

**If your repo also uses beads, install this before `bd init`.** `bd init` chains into an existing
native hook, but claims `core.hooksPath` when it finds none — which installs the guard dead.

**Already onboarded before this existed?** Re-run it. A guard installed by the older version may be
silently dead, and nothing in your repo will tell you; only re-running checks.

**One inversion worth knowing:** where `core.hooksPath` points *inside* the working tree (beads'
`.beads/hooks`, which `bd init` commits), the hooks are **tracked files that travel with a clone** —
the "hooks are per-clone and cannot be committed" premise above has that exception.

**Using the pre-commit framework instead?** the onboarding writes `.config/pre-commit-config.yaml` for you (prek). The commit entry is `uv run blueprint gate hook` (guard, preset drift, secret scan, ruff, one process), from the `blueprint` dev dependency the onboarding adds, pinned by git tag. The shelf ships no hook repository.

## 3. The resolver block, in the project's `AGENTS.md`

This is the only thing duplicated per repo — tiny and stable. It reaches the full loop from the local
shelf clone (which every contributor has anyway), touching GitHub only on greenfield or a real
adopt/promote — never just to start a session.

**Paste it once, in its own region.** There is no projector any more (the `resolver-block` operation went with `python/tools/onboard`): the
block lives in a marker-delimited region of the target file, outside every other tool's managed region (this repo's own `AGENTS.md`
already carries two from `bd`). The text below is the block:

> ### The shelf — shared micro-software you consume
>
> This project consumes **the shelf** (`github.com/yoselabs/shelf`) — shared, ownable,
> contract-guaranteed software pieces, pinned in `pyproject.toml` by git tag. Reach for it before
> hand-rolling substrate; adopt only if **DEEP · STABLE · WINS**; contribute back by *promotion*.
>
> **Three things fire the loop**, not one: substrate glue you are about to write; a bug whose root
> cause was a *dependency's* behaviour; and — the quiet one — a dependency that worked fine and was
> merely **verbose**, where you wrote an expression and thought "why isn't this a method?". "Stop
> caring about X" includes how much you must type to use X. Promote the **thing** a domain has (a type
> the consumer holds), name it `any-<domain>`, never `<lib>-extra`.
>
> **Full behaviour = the shelf loop.** Resolve it **once per session, lazily** — the first time you
> consider adopting or promoting substrate, never at startup:
>
> 1. Find the local clone: `$SHELF_HOME` → `../shelf` → `~/Workspaces/shelf`.
> 2. If absent (greenfield), clone it once: `git clone https://github.com/yoselabs/shelf ~/Workspaces/shelf`.
> 3. Read `<shelf>/docs/agent-loop.md` and follow it. Load once; cache for the session.
>
> Never hit GitHub to start a session or to write code — only to clone (once) or during an actual
> adopt/promote (a lazy `git pull` at that checkpoint). Never commit a local `path=`/editable shelf
> source (the guard from §2 blocks it).

The **DEEP · STABLE · WINS** gate is deliberate: it keeps "reach for the shelf" from degrading into
"add a dependency for everything." Reuse is encouraged; the wrong abstraction is not.

## 4. Inherit the linter reference (copy, then own)

The shelf's quality bar is a **config-preset**, not a CLI ([ADR 0004](adr/0004-linters-are-a-config-preset.md)):
copy the `[tool.ruff|codespell|coverage]` blocks + the `justfile` recipes + the `dev` dependency-group
from this repo into yours, then override anything you genuinely need to. Full toolchain and the exact
copy list: **[linting.md](linting.md)**. `just check` green (whole-repo, no carve-outs) is the bar.

`blueprint apply` does this copy for you (python+uv only), per table rather than overwriting: a project that already has its own
`[tool.ruff]`, `ruff.toml` or `pyrefly.toml` keeps it exactly as written. The tables come from the preset packaged in `blueprint`
(rule lists, error kinds, size caps), so no shelf clone is needed.

## 5. Pin the tools (mise)

Every tool that builds or tests the repo (uv, just, prek, bd, an engine editor) is pinned exactly in a committed `.config/mise.toml`
and locked with per-platform checksums in `.config/mise.lock` ([ADR 0024](adr/0024-mise-pins-every-repo-tool.md)). The preset's
`tools` recipe installs them with `mise install --locked`, leaving the user's own mise config out. After a fresh
clone run `mise trust --yes && MISE_IGNORED_CONFIG_PATHS="$HOME/.config/mise" mise install --locked` as plain commands (until the trust every mise shim refuses, uv
included), then the stack's sync and `bd bootstrap`; after a pin bump, `just tools`. `gate.clean-clone` runs the same steps. blueprint's `stack.tool-pins` checks the pins on every commit and
`stack.tools-installed` checks this machine's versions in the audit. Agent CLIs (codex, claude code, opencode, gemini) are never pinned: they update themselves per machine, and `stack.agent-cli-pins` flags a pin (the list is `blueprint/tools.toml`); a machine-owned tool such as git gets a minimum (`git = ">=2.40"`), not an exact pin. A repo that declares LFS patterns is also checked
for binaries outside LFS (`gate.lfs-binaries`) and, in the audit, for this clone's LFS filter (`gate.lfs-installed`); `gate.git-config-clean` flags a stray `core.worktree` or `core.bare` in the clone's config.

Blueprint advertises each tool's version as a floor exported from the shelf lock (`python/tools/tool_versions`). Raising a floor is a breaking event for consumers (a repo locking below it fails `stack.python-uv.locked-parity`), so a blueprint release's notes list which floors moved. `just stale-pins` (network, report only, never a gate) writes `.cache/stale-pins.md` listing floors more than one minor behind PyPI.

## 6. Migrating a gate rendered before modules and `[script]`

Two changes break an older consumer on its next `blueprint gate render` or audit; neither has a fallback (the shelf keeps no backward compatibility).

**Code folders are declared, not detected.** A node folder below the root (`frontend/`, `web/`) used to be found by looking for its `package.json`; it is
now rendered only when `.config/blueprint.toml` declares it. A repo that does not fails `gate.module-declared`, and its `ui::` steps vanish from the gate:

1. Declare each folder (named by the folder, never by its stack): `[[module]]` with `path = "frontend"` and `stack = "node"` (`frameworks = [...]` optional).
2. Run `uv run blueprint gate render`: it writes `.config/blueprint/modules/<folder>.just` and creates `<folder>/mod.just` once (your own recipes; never overwritten).
3. Python folders below the root: declare them the same way and create `<folder>/mod.just` yourself (it may be empty).
4. `just --dry-run check` must resolve; `gate.module-declared` and `gate.module-snippets` must pass.

**Bash recipes are `[script]`, not shebangs.** The rendered base sets `script-interpreter`; `gate.just-script` fails a bash shebang recipe or `[script('bash')]` without it.
Re-run `blueprint gate render` to replace the rendered parts; convert your own recipes by dropping the `#!/usr/bin/env bash` and `set -euo pipefail` lines and adding `[script]` above the recipe.
Add `[arg('<param>', pattern='a|b')]` to a recipe whose parameter the body compares against fixed words (`gate.just-arg`).

## 7. Moving a repo many releases at once

`uv lock` fails on a shelf package that no longer exists at the new tag, before the new engine can say why. So judge the pins first, with the engine at the target tag:

1. `uvx --from "git+https://github.com/yoselabs/shelf@blueprint-vX.Y.Z#subdirectory=packages/blueprint" blueprint --repo . --concern stack`: the subdirectory depends on the tag (`packages/blueprint` or `python/blueprint`). `stack.shelf-sources` names each package that was **renamed** (its new name) or **removed** (what replaces it), from `shelf_sources.toml`. The target engine's release inventory supplies each package's subdirectory; an upgrade moves that path together with the tag.
2. A renamed package: rename the dependency, its `[tool.uv.sources]` key and `python/<name>` folder, and the module (`any_gate` becomes `gate_runner`); `blueprint apply` rewrites the pyproject lines.
3. A removed package: move off it. Until then hold it at its own last tag (`argparse-mcp-v0.1.0`); a held removed package is not counted as a second snapshot tag.
4. Then set every other shelf source to `blueprint-vX.Y.Z`, `uv lock`, `uv sync --locked`, `uv run blueprint gate render`, and audit.

A change that renames or removes a shelf package adds its row to `shelf_sources.toml` in the same commit.
