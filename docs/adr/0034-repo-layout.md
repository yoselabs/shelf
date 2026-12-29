---
id: 0034
title: Repo layout: one code base at the root, several in app or language folders
statement: One code base sits at the root; apps use backend/ and frontend/, libraries python/ and typescript/; each workspace stays in its language folder; the stack contract is a committed file.
concerns: [gate, packaging]
status: accepted
decided_by: owner
updated: 2026-12-29
distilled_into: N/A — self-enforcing via the blueprint audit row layout.stacks-in-own-folders and the per-stack-root gate render
---

# 0034 — Repo layout

Owner decision 2026-11-28 (bead shelf-e722; a2kay is the first repo to move).

## Decision

- **One code base** (node used only as a tool, for example Tailwind or a bundler step) stays at the repo root.
- **Several code bases** (each with its own dependencies, tests and build) use `backend/` and `frontend/` in apps; libraries keep `python/` and `typescript/`. Each language's workspace files and packages live inside its folder: `python/pyproject.toml`, `python/uv.lock`, `python/<name>`; `typescript/package.json`, `typescript/pnpm-lock.yaml`, `typescript/<name>`. The root holds repo-level files only: `justfile`, `AGENTS.md`, `mise.toml`, `.blueprint/`, `docs/`, deploy files (`Dockerfile`, compose).
- **A workspace** (uv or pnpm) appears when a stack gets its second package, never for one package.
- **`packages/` holds libraries**, never an app; in a library repo each language folder holds its packages, demo pages included.
- **The contract between stacks is a committed file** (an `[[edge]]` `via`), never a package both import.
- **Blueprint** detects a stack at the root or one folder down, judges each root with its own profile, and renders each stack's gate steps to run in its folder. A step reads only its own folder, so a frontend edit runs no Python step. The audit row `layout.stacks-in-own-folders` fails a repo with two code bases where one sits at the root and names the `git mv` fix; a repo may waive it (ADR 0018).
- A "code base" is a language-family stack (the `family` of its profile) except `node-tooling`, which is a tool.

## Packages, workspaces and commands

Owner, 2026-12-29.

- A workspace says one code base holds several packages. It is not a third layout: the layout says where code bases sit (the root, or a folder each).
- A uv workspace member is its own project (its own manifest, tests and version) and has no justfile. `just test`, `lint`, `format` and `check` run from inside its folder act on that package.
- The root `just check` alone decides whether a push goes through. A run from a package folder records no pass for the gate, and its suite receipts are the ones the root run reuses.
- The repo root has no `dev` recipe in a library repo: there is nothing to run.
- Folder names stay as above. Several independent projects of one language beside each other are not supported until a repo needs them.

## Rejected

- **Options** (`src/`, `server/`, `ui/`, `apps/*`): the owner wants one rule. Folder names are fixed.
- **A workspace for two stacks of different languages**: the stacks share no package manager; a workspace would be a root file for nothing.
- **A config-only root `pyproject.toml`** to keep the engine reading the root: it hides where the code is; the engine learns the stack roots instead.

## History

- 2026-11-28: decided by the owner; a2kay (Python at root + `ui/`) is the reference case.
- 2026-12-18: amended by ADR 0043: one code base is the root and never sits in a folder; each service is judged on its own.
- 2026-12-28: owner decision: library repos keep `python/` and `typescript/`.
- 2026-12-29: owner: a package gets its commands from the folder they run in, not from a justfile of its own.
