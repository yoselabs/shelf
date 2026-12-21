---
id: 0043
title: A repo is one service at its root or many services at paths; each is judged on its own
statement: One stack is the repo root; several stacks each sit at a path, never one at the root. Per service: its stack's own layout (Python: src/<pkg>/ with tests beside it), at most 25 files a folder, a file warns at 500 lines and fails at 800.
concerns: [gate, stack]
status: accepted
decided_by: owner
updated: 2026-12-21
distilled_into: N/A — self-enforcing via the blueprint audit rows layout.stacks-in-own-folders and layout.service-structure
---

# 0043 — One service or many services, each judged on its own

Decisions of the owner on bead shelf-nbmm.74, 2026-12-18, recorded verbatim in the quotes below.

## Decision

- **Two shapes only.** "root folder = one service = one stack, no sub-folder; or root = many services each at a path (a path can be '.')". A one-stack repo with `backend/` fails; a two-stack repo with a stack at the root fails (`layout.stacks-in-own-folders`; amends ADR 0034, whose folder names `backend/` and `frontend/` stay).
- **Judge per service.** "Yes, per service": the structure rows run once per `[[module]]` path, or per detected code base, with the layout its stack expects. `src/` is Python's layout only: every stack has its own layout, defined per stack in its standard.
  - Python: the package under `src/<pkg>/`, tests in `tests/` beside `src/`, never inside the shipped package.
  - Node: no `src/` rule. Node's layout is still to be defined (open, tracked in a bead to be filed).
- **Numbers**, "25 files, 500/800 lines": a folder over 25 code files fails; a file over 500 lines warns (a notice, the row passes); over 800 fails. A 678-line file only warns. Fixtures, test data, vendored code, snapshots and migrations are not code files.
- **Tooling is not a stack.** A `package.json` with no runtime `dependencies`, no framework, no `dev`/`start`/`serve`/`preview` script and no TypeScript or test runner is `node-tooling`; each manifest is classified on its own, so a tooling file at the root no longer hides the app below it. The row prints the classification once; `[[module]]` at that path declares it a service.
- **A uv workspace root is no service**: its members are libraries (ADR 0034, `packages/` holds libraries) and the row leaves them alone.
- **Tension left open**: ADR 0034 layer folders against feature folders inside a service. This ADR caps folder size only; a feature-folder convention is a later decision.

## Rejected

- **A cap that is a lint failure to hand-tune per repo**: structure controls size, so a folder over 25 files means a missing boundary; an exception is a scoped `[[override]]` with an expiry.
- **Judging the repo as one tree**: a 25-file frontend folder would hide behind the backend's tidy one; the evidence from the iorlas fda build (feedback items 15 and 20) cost about 5 hours of rework.

## History

- 2026-12-18: written from the owner's decisions on shelf-nbmm.74, with beads shelf-nbmm.101 and shelf-nbmm.112.
- 2026-12-21: accepted by the owner: "d23 - yes, but src - is a part of python layout only. every tech stack should have it's own layout". The `src/` rule for Node is dropped; Node's layout stays open. The rows `layout.service-structure` and `layout.stacks-in-own-folders` currently enforce `src/` for node and must be changed to follow this ADR (not done here).
