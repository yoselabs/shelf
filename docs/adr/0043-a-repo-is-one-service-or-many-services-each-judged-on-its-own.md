---
id: 0043
title: A repo is one service at its root or many services at paths; each is judged on its own
statement: One stack is the repo root; several each sit at a path, never one at the root. Per service: its stack's own layout (Python: src/<pkg>/), 25 files a folder, 500/800 lines, as a shrink-only ratchet.
concerns: [gate, stack]
status: accepted
decided_by: owner
updated: 2026-12-30
distilled_into: N/A — self-enforcing via the blueprint audit rows layout.stacks-in-own-folders and layout.service-structure
---

# 0043 — One service or many services, each judged on its own

Decisions of the owner on bead shelf-nbmm.74, 2026-12-18, recorded verbatim in the quotes below.

## Decision

- **Two shapes only, for Python and Node alike.** *One service:* the root is the service, with its manifest and lock file there, and no `backend/` or `frontend/` folder. A second package may still join it through a root workspace. *Several parts:* none sits at the root. Each has its own folder, manifest, tool settings and tests. An app with a backend and a UI is this kind, also when both are TypeScript. A repo with one service in a sub-folder fails. (ADR 0034 uses `backend/` and `frontend/` for apps, `python/` and `typescript/` for libraries.)
- **Judge per service.** "Yes, per service": the structure rows run once per `[[module]]` path, or per detected code base, with the layout its stack expects. `src/` is Python's layout only: every stack has its own layout, defined per stack in its standard.
  - Python: the package under `src/<pkg>/`, tests in `tests/` beside `src/`, never inside the shipped package.
  - Node: no `src/` rule. Node's layout is still to be defined (open, tracked in a bead to be filed).
- **Numbers**, "25 files, 500/800 lines": a folder over 25 code files fails; a file over 500 lines warns (a notice, the row passes); over 800 fails. A 678-line file only warns. The numbers are a shrink-only ratchet, not a fixed verdict (owner 2026-12-22): existing oversize is frozen at today's count and cannot grow; a new file or folder over the number fails.
- **Reconciled with doctrine and ADR 0026.** Doctrine 5, "Structure controls size, not caps", holds: an oversize file or folder is a missing boundary, and the ratchet only stops it growing while it is split; it is not a cap that excuses the size. ADR 0026 (checkpoints follow facts, never size) is untouched: the row applies because the repo has code, and only its number is a ratchet. Doctrine is not edited. Fixtures, test data, vendored code, snapshots and migrations are not code files.
- **Tooling is not a stack.** A `package.json` with no runtime `dependencies`, no framework, no `dev`/`start`/`serve`/`preview` script and no TypeScript or test runner is `node-tooling`; each manifest is classified on its own, so a tooling file at the root no longer hides the app below it. The row prints the classification once; `[[module]]` at that path declares it a service.
- **A uv workspace root is no service**: its members are libraries (ADR 0034) and the row leaves them alone.
- uv and pnpm workspaces at the root stay supported.
- **[proposed]** TypeScript parts share one pnpm workspace: a minimal private root `package.json` (only `engines` and `packageManager`, so it stays tooling), `pnpm-workspace.yaml` with a catalog for versions that must match (Zod), one lock file. Languages do not share a workspace.
- **[proposed]** A service is used only through its contract. A backend exports one `contract` entry with its request and reply shapes, in files that import only Zod. TypeScript consumers in the same repo use `import type` from it and nothing else. Package `exports` and a lint rule enforce this.
- **[proposed]** Every service commits its generated `openapi.json`, and the check fails when it is stale. Types are generated from it only across a language or repo boundary (a Python backend, as in a2kay).
- **[proposed]** Services deployed at different times compare `openapi.json` with `main` for breaking changes.
- **[proposed]** Replies are validated against their shapes in tests.
- **Node's layout** is one folder per feature with `routes.ts`, `service.ts` and `repository.ts`, only the repository querying the database. Feature folders for Python stay open.
- **Tension left open**: ADR 0034 layer folders against feature folders inside a service. This ADR caps folder size only; a feature-folder convention is a later decision.

## Rejected

- **A cap that is a lint failure to hand-tune per repo**: structure controls size, so a folder over 25 files means a missing boundary; an exception is a scoped `[[override]]` with an expiry.
- **Judging the repo as one tree**: a 25-file frontend folder would hide behind the backend's tidy one; the evidence from the iorlas fda build (feedback items 15 and 20) cost about 5 hours of rework.
- **[proposed]** **Two standalone Node projects with generated types:** a forgotten regeneration shows late, and the owner wants errors while editing.
- **[proposed]** **Installing the backend as a dependency copy:** Node does not run TypeScript from under `node_modules` (`ERR_UNSUPPORTED_NODE_MODULES_TYPE_STRIPPING`), and the pages would carry the whole backend.
- **[proposed]** **A third package holding only shapes:** one more thing to maintain. The `contract` entry gives the same boundary.

## History

- 2026-12-18: written from the owner's decisions on shelf-nbmm.74, with beads shelf-nbmm.101 and shelf-nbmm.112.
- 2026-12-21: accepted by the owner: "d23 - yes, but src - is a part of python layout only. every tech stack should have it's own layout". The `src/` rule for Node is dropped; Node's layout stays open. The rows `layout.service-structure` and `layout.stacks-in-own-folders` currently enforce `src/` for node and must be changed to follow this ADR (not done here).
- 2026-12-22: owner ruling ("Yes to all four"): the numbers are a shrink-only ratchet; existing oversize is frozen at today's count, and a new file or folder over the number fails. Reconciled with doctrine 5 and ADR 0026 in the decision text. The rows did not implement the ratchet yet.
- 2026-12-22: `layout.service-structure` implements both: the numbers are a shrink-only ratchet through `ratchet.py` (record `.config/ratchets.json`, key `layout.service-structure`, locked by `blueprint gate ratchet --lock`), and a node service has no `src/` rule. Each stack's layout is registered in its own module (`blueprint.stack_seam`).
- 2026-12-28: owner decision: library repos keep `python/` and `typescript/`.
- 2026-12-30: the owner restated the two kinds: "one type is that it is a root folder is a service, so we don't create folder backend frontend at all", the other has each folder as "its own like service or project. Encapsulation, that's the key. But also support UV and PNPM workspaces in the root." On shared types: "I'm kind of inclined towards the idea that it's fine like to import things directly", with checks that show errors in real time and no forgotten regeneration. The workspace with a `contract` entry was proposed on that basis; the owner had not objected when this was written.
