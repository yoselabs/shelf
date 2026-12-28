---
id: 0034
title: Repo layout: one code base at the root, several in app or language folders
statement: One code base stays at the repo root; several use backend/ and frontend/ for apps, python/ and typescript/ for libraries; each workspace stays in its language folder; the stacks' contract is a committed file.
concerns: [gate, packaging]
status: accepted
decided_by: owner
updated: 2026-12-28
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

## Rejected

- **Options** (`src/`, `server/`, `ui/`, `apps/*`): the owner wants one rule. Folder names are fixed.
- **A workspace for two stacks of different languages**: the stacks share no package manager; a workspace would be a root file for nothing.
- **A config-only root `pyproject.toml`** to keep the engine reading the root: it hides where the code is; the engine learns the stack roots instead.

## History

- 2026-11-28: decided by the owner; a2kay (Python at root + `ui/`) is the reference case.
- 2026-12-18: amended by ADR 0043: one code base is the root and never sits in a folder; each service is judged on its own.
- 2026-12-28: owner decision: library repos keep `python/` and `typescript/`.
