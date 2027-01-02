---
id: 0034
title: Repo layout follows manifest roots and gate coverage
statement: Manifests define roots; a Python workspace and its members form one root; each Node part owns its files and owes its checks; every root must be checked by the gate; the stack contract is a committed file.
concerns: [gate, packaging]
status: accepted
decided_by: owner
updated: 2027-01-02
distilled_into: docs/agents/architecture.md — Repo layout; blueprint audit row layout.stacks-in-own-folders and per-stack-root gate render
---

# 0034 — Repo layout follows manifest roots

Owner decision 2026-11-28 (bead shelf-e722; a2kay is the first repo to move).

## Decision

- **Placement advice**: [agent architecture — Repo layout](../agents/architecture.md#repo-layout). Folder names do not decide validity: manifests define roots, a workspace and its listed members form one root of that language, and a folder may hold two languages.
- Code outside any manifest root fails the layout audit, as does a package unlisted by an enclosing workspace of its language. Support folders, generated outputs and declared modules retain their own rules.
- Where code goes is decided by [ADR 0043](0043-a-repo-is-one-service-or-many-services-each-judged-on-its-own.md) (one service at the root, or a folder per part). **[proposed]** Between parts, what passes is the `contract` entry for types, and the committed `openapi.json` across a language or repo boundary.
- The root holds repo-level files: `justfile`, `AGENTS.md`, `mise.toml`, `.config/blueprint/`, `docs/`, deploy files (`Dockerfile`, compose).
- **`packages/` holds libraries**, never an app; in a library repo each language folder holds its packages, demo pages included.
- **The contract between stacks is a committed file** (an `[[edge]]` `via`), never a package both import.
- **Blueprint** runs Python steps per root, in that root's folder and environment. Additional roots have distinct recipes, input scopes and test receipts. Existing single-root gate renders stay byte-identical. A shape the gate cannot cover fails `layout.stacks-in-own-folders`: a Node root without its own or a workspace lock file, a lone Python root deeper than one folder, inferred undeclared Python workspaces, workspace members or test paths omitted by the adapter, and languages without a rendered gate. Standalone Node roots are each gated; join them in a workspace when they share code; move an undetected lone Python root to a detectable location; declare Python workspaces explicitly.
- A "code base" is a language-family stack (the `family` of its profile) except `node-tooling`, which is a tool.
- **A part owns its files, and several parts may share one verdict.** Each Node part owes lint, types, tests, a coverage minimum, architecture and unused-code checks. Shared settings and complete dependency graphs preserve cross-part context; findings belong to the deepest owning part.
- A declared Node part with no `package.json` in its folder or any ancestor inside the repo is an **embedded-script part**. It owes one embedded-script-lint obligation instead of the six Node obligations: `check` reaches `js-lint`, `check-all` reaches `js-lint-all` with all files selected, and that existing linter covers the part's files. Missing execution or coverage is red under the part's folder. Only a confirmed project and job override makes the obligation not apply. Any owning `package.json`, including an enclosing workspace manifest, makes the part owe all six.

## Packages, workspaces and commands

Owner, 2026-12-29.

- A workspace says one code base holds several packages; placement follows the linked decision tree.
- A uv workspace member is its own project (its own manifest, tests and version) and has no justfile. `just test`, `lint`, `format` and `check` run from inside its folder act on that package.
- The root `just check` alone decides whether a push goes through. A run from a package folder records no pass for the gate, and its suite receipts are the ones the root run reuses.
- The repo root has no `dev` recipe in a library repo: there is nothing to run.

## Rejected

- **Passing an unchecked root**: placement cannot excuse missing gate coverage.
- **A workspace for two stacks of different languages**: the stacks share no package manager; a workspace would be a root file for nothing.
- **A config-only root `pyproject.toml`** to keep the engine reading the root: it hides where the code is; the engine learns the stack roots instead.

## History

- 2026-11-28: decided by the owner; a2kay (Python at root + `ui/`) is the reference case.
- 2026-12-18: amended by ADR 0043: one code base is the root and never sits in a folder; each service is judged on its own.
- 2026-12-28: owner decision: library repos keep `python/` and `typescript/`.
- 2026-12-29: owner: a package gets its commands from the folder they run in, not from a justfile of its own.
- 2026-12-29: owner: manifests define roots, workspaces group listed members per language, and placement is advice. The audit rejects coverage gaps; Python gates check additional standalone roots.
