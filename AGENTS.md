# AGENTS.md — shelf: start here

The shared home of small, **ownable**, **composable**, **contract-guaranteed** software pieces, reused across separate apps
(a2kay, a2web, …) instead of re-written. Working name; branding deferred.

The map and the working agreement: stable rules and where things live. Never evolving instance data (package roster, backlog,
fitness records); those have derived homes, linked below. A package count or roster here is a bug → delete it.
The only instructions file (Claude Code, opencode, Codex, …); no `CLAUDE.md`.

## Read in this order

1. [docs/doctrine.md](docs/doctrine.md): the why, the load-bearing ideas.
2. [docs/constitution.md](docs/constitution.md): the operating rules that follow.
3. [CONTEXT.md](CONTEXT.md): the vocabulary (**types only**, never instances).
4. The working agreement below, then the `docs/agents/` files by trigger (table at the end).

## The working agreement

### Done

`just check` green (whole-repo linters, types, architecture; tests the change reaches). No carve-outs: "pre-existing", "unrelated
file", "a separate change" are not done. `just check-all` (every test, coverage floor) runs only before a release tag. Natively on macOS or Linux, one way. Details:
[docs/agents/gate.md](docs/agents/gate.md). This toolchain is the reference every consumer inherits ([docs/linting.md](docs/linting.md),
a config preset, not a CLI: ADR 0004).

Fresh clone, as plain commands: `mise trust --yes && MISE_IGNORED_CONFIG_PATHS="$HOME/.config/mise" mise install --locked` → `uv sync --project python --locked` → `pnpm --dir typescript install --frozen-lockfile` → `bd bootstrap` →
`prek install -c .config/pre-commit-config.yaml` (a clone made before 2026-11-30 re-runs it once). The same, idempotent and timed: `sh .config/blueprint/workspace-init` (the SessionStart hook runs it; an untrusted mise config is
diagnosed, never trusted for you). After a pin bump: `uv run --project python just tools`.
Never install those tools another way.

### Constitution, the load-bearing rules

- **Files are truth; indexes are derived.** Never hand-edit a catalog or index → project it.
- **One concept per file** (one use case, contract, primitive).
- **Structure controls size, not caps.** A big file = a missing boundary, not a lint failure.
- **Protection is earned.** A contract is born `candidate` (inert) until a live consumer breaks without it. Never protect on fear.
- **Adopt conservatively, promote aggressively** (ADR 0006). *Pulling* a shelf dependency: only if DEEP·STABLE·WINS, else
  duplicate. *Writing* generic substrate: promote it to the shelf in the moment (extracted, never invented); "feels reusable"
  is enough, no 2nd consumer needed. Three triggers (ADR 0015): glue you are about to write, a bug rooted in a dependency, a
  dependency that made you *type too much* → extract the **thing** the domain has, name it `any-<domain>`.
- **Decay and reconciliation are mandatory.** Unreused past TTL → remove (never deprecate). A recurring pass merges, splits,
  deletes, demotes the catalog with hindsight.

### The one invariant

A shelf package **never imports a consumer app** (a2kay, a2web, a2kit, …): the arrow points up into the apps. Enforced by the
import-linter `forbidden` contract in [python/pyproject.toml](python/pyproject.toml) (`just arch`; ruff TID251 covers `python/*/tests`).
Need a consumer's type → the arrow is backwards.

### Conventions

- Tests first: the failing use-case scenario before the implementation.
- Gherkin (pytest-bdd, `python/<name>/tests/features/*.feature`) only where the steps are shared (`mcp-steps`, `json-match`, a2effect's
  refusal step); a package's own logic stays plain pytest. A generic step or test double lives in the `testing` module of
  the package it fakes (pytest/pytest-bdd only behind a `testing` extra), or a new package only where none is related.
- Versions are git tags, namespaced per package (`any-llm-v0.2.0`). Never delete a tag.
- A change is a bead with acceptance criteria. Bigger than a bead → a mission, `docs/missions/<name>/` (proposal, design,
  tasks), optional; its decision ends in an ADR. No spec tool: tests are the contract.

## How the repo is organized

- `typescript/`: the TypeScript libraries and factory app (pnpm workspace).
- `python/`: the Python software (uv-workspace members), versioned by git tag. Roster: [catalog/README.md](catalog/README.md) (derived).
- The ontology, flat files (ADR 0003), projected into READMEs by `just catalog` (never hand-edit the READMEs):
  - `catalog/`: one manifest per package (supply).
  - `use-cases/`: one file per (consumer × software): why the consumer depends, what it needs. Consumers derive from these;
    zero active ⇒ orphaned (constitution Article VIII).
  - `ledger/`: append-only fitness record (request → delivery → verdict → cost).

## Consuming and contributing

- **Blueprint** (`skills/blueprint/`, engine `python/blueprint/`): the standard for every software repo, this one included.
  `/blueprint` starts or audits a repo; the audit changes nothing, remediation follows the owner's yes.
- [docs/skill-authoring.md](docs/skill-authoring.md): building a skill (cost, layout, triggering, wording, scripts, evals, state).
- [docs/consuming-the-shelf.md](docs/consuming-the-shelf.md): onboarding a consumer (git+tag dependency, commit guard, resolver block).
- [docs/agent-loop.md](docs/agent-loop.md): the loop every consumer's agent applies (fetch cadence, adopt vs promote, RECONCILE).
- Contribute back by promoting aggressively (ADR 0006); read the constitution's Articles VI–VIII first.

## Decisions and the backlog

- Backlog = kanban = beads (`bd`). No backlog file, no board; don't start one. `bd ready` is the curated actionable view
  (`bd list --all` for everything). Close beads as they finish. Commands and conventions:
  [docs/agents/issue-tracker.md](docs/agents/issue-tracker.md).
- `bd` tracks work only: never `bd remember` or `bd prime` for memory (this overrides bd's own guidance).
- bd's workflow reaches each session through the `bd prime` SessionStart hook (Claude Code, Codex). No hook (opencode) → run
  `bd prime` at session start. Never `bd setup` a recipe that writes into AGENTS.md.
- [docs/adr/](docs/adr/): living ADRs, one per topic. Read the generated [docs/adr/INDEX.md](docs/adr/INDEX.md); open an ADR
  only to challenge it. Flow: [ADR README](docs/adr/README.md).
- [docs/missions/](docs/missions/): scoped future objectives. [docs/thoughts/](docs/thoughts/): origin exploration, not
  authoritative.

Stricter rule → `just consumer-preview` before merge; any step “new with this release” → hold the change until after the release.

<!-- blueprint:begin -->
## Working agreement (managed by blueprint; do not edit between the markers)

Done = the bead's scenarios green and `just check` green. Never `--no-verify`. Code commit/push only on the owner's yes.
Hand over a branch only with `just preflight` green (includes arch); forbidden to run it → report `preflight not run: <reason>` for the coordinator to run green before accepting.
Task sync is always allowed, including under "don't push"; keep auto-push enabled.
Gate: `just check`, bare (no `|`, `>`). Run before `git push`; the hook then skips. One run per tree: never again on an unchanged tree. `just preflight` (about a minute) after writing the first implementation file and again before reporting: the quick steps and the whole-repo rules the gate shows last. Slow → background. Red → read its log, don't re-run. While fixing a red step, rerun only it with `just <step>`, then the whole preflight once at the end; otherwise never run parts alone. Verify with the repo's `just` recipes, never the tools raw (`uv run ruff`, `pyrefly`, `pytest`): a raw call skips the gate's receipts and its flags drift from the gate's.
Search with `rg`, never `grep` or `find`. No `head` or `tail` on gate or test output without need.
Read a file below when its trigger applies, not before.

| file | read when |
|---|---|
| [docs/agents/constitution.md](docs/agents/constitution.md) | before changing anything: how work is done here |
| [docs/agents/working-with-agents.md](docs/agents/working-with-agents.md) | at session start and handoff: loop, rules, survey |
| [docs/agents/gate.md](docs/agents/gate.md) | when a check fails, or you add one or touch hooks |
| [docs/agents/testing.md](docs/agents/testing.md) | before writing or changing any test |
| [docs/agents/architecture.md](docs/agents/architecture.md) | before adding a module, dependency or layer |
| [docs/agents/issue-tracker.md](docs/agents/issue-tracker.md) | before creating, claiming or closing work (`bd`) |
| [docs/agents/editing.md](docs/agents/editing.md) | before changing more than three sites at once |
| [docs/agents/domain.md](docs/agents/domain.md) | before naming a concept or recording a decision; index: `docs/adr/INDEX.md` |
| [docs/agents/agent-briefs.md](docs/agents/agent-briefs.md) | before briefing an in-session coding agent, and before merging its branch |
| [docs/agents/writing-for-agents.md](docs/agents/writing-for-agents.md) | before writing text an agent reads: AGENTS.md, docs/agents, a skill, a prompt, a helper's brief |
| [docs/agents/python.md](docs/agents/python.md) | before writing or changing python code |

Run `/blueprint` to audit this repo's setup; it changes nothing until the owner says yes.
<!-- blueprint:end -->
