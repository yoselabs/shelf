---
id: 0036
title: The project (a folder with its own manifest) is the unit config and gate logs are scoped by
statement: A project is a folder with a manifest; waivers and overrides take an optional `project = "<folder>"`, the gate tags lines `project:step`; each Node part is judged alone, a Python workspace member shares its root's step set.
concerns: [gate, packaging]
status: accepted
decided_by: owner
updated: 2027-01-02
distilled_into: blueprint projects.py, runner.py (Row.project, project_problems), gate-runner --label / --invoked-from, render.py _label_flags
---

# 0036 — The project is the scope unit

Owner decision 2026-11-28 (bead shelf-mcnp): "stack" is the wrong word for a scope key, since a uv or pnpm workspace has many packages in one language stack. The unit is a **project**; the owner did not object to the name.

## Decision

- **Project** = a folder with its own manifest (`pyproject.toml`, `package.json`, `Cargo.toml`, `go.mod`): a single project, a workspace member, `backend/`, `frontend/`. Node ownership finds parts at any depth; a declared manifest-less part retains its folder as its scope (ADR 0034). Python discovery excludes support and dependency folders; `packages/*` counts when the uv workspace names it. A `detection` override skips a path. `stack.*` rows keep their name: they name language toolchains.
- **`project = "<folder>"`** is optional on `[[tool.blueprint.waivers]]` and `[[override]]`. The root project is `"."`. It applies the entry to the rows of that project only; no `project` is repo-wide, as before.
  - A **Node obligation row's project** is its owning part's folder. Other `stack/<name>` rows use the stack's toolchain folder via `stack_roots`; repo-wide rows have none. The project is not part of the row's id, key or set hash.
  - An unknown project is a problem listing the valid folders. A `project` on a repo-wide row is a problem (drop it). A `project` whose checkpoint is judged for other projects only is a notice ("excuses nothing").
  - A waiver with `project` keeps the waiver rules: reason, `since`, `until` within 90 days (ADR 0018). A path-scoped override with `project` also drops only offenders under that folder.
  - **Edges** (`[[edge]]`) take no `project`: an edge already names two stacks and a contract file.
- **Each Node part is judged alone**, including workspace members and nested parts. It resolves local settings before workspace settings, retains complete import and usage graphs, and reports findings for its own files. A parent's execution gives a child no automatic credit; the child's owed checks need execution and file coverage evidence. Node obligations accept only confirmed project and job overrides, never a waiver.
- A uv workspace member is still not a second step set; `test`, `lint`, `format` and `check` run from inside it narrow to that member.
- **Gate output.** With two or more project folders, `.config/blueprint/base.just` passes `--label STEP=PROJECT:STEP` (and `--invoked-from`) to `gate_runner steps`, so each line of the gate is tagged: `ok   backend:test 12s`, `--- frontend:ui-types ✗`, `skipped backend:lint: ...`. The root project prints as `root`, a repo-wide step (`blueprint`, `secrets`) as `repo:`. Recipes and log files keep the step name. All steps already run in parallel from the repo root; a one-project repo renders and prints byte-identically to before.
- **Run from a project folder** (`blueprint check`, `just check`): only that project is judged. `blueprint check --repo backend` resolves the git root and drops the rows of other projects and the repo-wide ones. `just check` from `backend/` runs the steps tagged `backend:` and records **no pass** (`GateState.unjudged`), so a pre-push hook never skips a tree judged in part. From the root, or a folder no project holds, everything runs.

## Where a node-only folder keeps per-project settings (found 2026-11-28)

Nowhere in blueprint. `[tool.blueprint.*]` (gate paths, extra steps, test units, floors) is read only from the Python stack's `pyproject.toml` (`gate_py.manifest`); repo-level `[settings]`, waivers and overrides sit in the root `blueprint.toml`. A node folder's tools read their own config by presence (`biome.json`, `tsconfig.json`, `knip.json` or a `knip` key, `.dependency-cruiser.*`, `vitest` in `package.json`; `engines` and `packageManager` for the toolchain row). A package.json has no `[tool.*]` and blueprint reads no `blueprint` key from it.

## A per-folder `blueprint.toml` waits

It would hold a project's own waivers and settings beside its manifest, the way `[tool.*]` does for Python. It waits: no node folder needs a setting no tool config file holds, the root file with `project =` already scopes every exception, and a second discovery path (blueprint files) would make the project list depend on a file blueprint does not require. Trigger to revisit: a node-only or Rust/Go project needing a gate setting (paths, floors, units) that no tool config can carry.

## Rejected

- **`stack = "<name>"`** as the key: a workspace has many projects per stack; a stack key cannot scope one member.
- **`package`**: not every project is a published package (an app, `frontend/`). **`workspace`**: a single project is no workspace. **`scope`**: already an override's path key. **`root`**: collides with the repo root and `stack_roots`. **`app`/`module`**: wrong for libraries and a Python module.
- **A workspace tool (uv, pnpm, nx) calling blueprint per member**: blueprint would not judge the repo as one thing and the repo-wide rows would have no owner.
- **A global shelf-wide config**: exceptions are the repo's decision, recorded in the repo (ADR 0018).
- **A Python step set per workspace member**: ruff, pyrefly and the tests are cross-file; running them per member loses the whole-repo guarantee and multiplies Defender file opens.

## History

- 2026-11-28: decided with the owner's deferral lifted ("go"); name `project` not objected to.
