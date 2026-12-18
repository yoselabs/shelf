---
id: 0026
title: checkpoints follow facts about the repo, never its size; one override format
statement: Checkpoints apply because of facts (technology, surface, trait, what happens to a file), never file counts; the agent classifies the rest; every exception is one override. Amended 2026-11-28.
concerns: [stack, gate, workflow]
status: accepted
decided_by: owner
updated: 2026-11-28
distilled_into: blueprint facts.py (facts, evidence, closed lists, classification), profile.py ([[override]] with scope, [profile] classified/rejected), checkpoints.py (`blueprint --list`), stack.py (requires = shipped-image | deployed), tools/changed.py and the justfile (changed-file linting); bead shelf-6q1
---

# 0026 — checkpoints follow facts about the repo, never its size; one override format

## Decision

- **Facts turn checkpoints on.** Using a technology turns on all of its checkpoints (a Dockerfile: hadolint, the
  formatter, digest pins, something builds it). What the repo is and what happens to a file add more: a CLI surface
  adds ADR 0025's `--help` checkpoints; a repo classified `ships-image` has a base-image updater; a compose file a deploy step applies is a deployed stack (the healthcheck and architecture policy).
  No checkpoint turns on or off by a count of files, so adding a file never flips a set of rules.
- **Detection reports facts and evidence; the agent classifies.** A fact means one thing only (a `bin` entry in a package.json). Evidence points without proving (an `mcp` dependency: a server, or a client library), with high
  or low confidence. The agent accepts facts and high-confidence evidence, and judges low-confidence evidence itself
  or asks the owner, as it does for what nothing detects (a game, a desktop app, library versus application).
- **The classification is recorded** in `.config/blueprint.toml` `[profile]`: kind, surfaces and traits, each
  with who decided (detected, agent, owner) and a justification the agent writes, or writes up from the owner's
  words. Rejected evidence is recorded with its reason and asked again only when the evidence changes.
- **Closed lists**: kind = library, application, infrastructure; surface = HTTP server, MCP server, CLI, web UI,
  desktop app, game; trait = deployed, ships an image, holds secrets, stores data, LLM-backed, scheduled jobs.
  A microservice is an application with a server surface and the deployed trait. The lists grow by an ADR.
- **A declaration only adds.** Declaring a surface or trait detection missed turns on its checkpoints; removing a
  checkpoint is always an override.
- **One override format.** Every exception to a blueprint checkpoint is an `[[override]]` in `blueprint.toml`: the
  checkpoint id, an optional scope (a path, a line, a compose service), the reason, who decided, and an expiry or an
  ADR. It replaces `[[profile.ignore]]` and the in-file markers (`# lenient:`, `# strict: no -e`, `x-policy-exempt`); the
  compose policy reads the same file (`conftest test --combine --policy policy .config/blueprint.toml <compose files>`; conftest 0.71.1 loads only `.json`/`.yaml` through `--data`, so the TOML goes in as an input, tried 2026-10-12). A linter's
  own suppression (`# noqa`, hadolint `ignored:`, `# shellcheck disable`) stays where the linter reads it and carries
  a reason. Every report lists every override at the top.
- **`blueprint --list`** lists each checkpoint, what it checks and the fact that turns it on, so an agent knows
  what to declare or override.
- **Per-file linters run on changed files.** A detected technology's per-file linters (hadolint, dockerfmt,
  shellcheck, shfmt, compose config, nix fmt, ruff) run on the files changed against the base branch; checks that
  read across files (type checking, architecture, dependencies) run whole-repo; `just check-all` runs everything.

Why: size tiers (shell-scripts, dockerfile-lite, compose-lite, 2026-10-11/12) picked rules by counting files, so
the count said nothing about what the repo is, and crossing it flipped a set of rules at once. Exceptions had grown
five shapes in two days.

## Rejected

- Size tiers ("light" profiles for a few files): not deterministic in the way that matters, and a file count is
  not a purpose.
- Detecting everything by heuristics: an `mcp` dependency fires on the shelf's mcp-bridge client library; a wrong
  guess is worse than one question to the owner.
- Exception markers in the files they except: each needed its own parser and none was listed anywhere.

## History

- 2026-10-12: grilled with the owner (grill-with-docs) after the size tiers shipped; accepted. Replaces the tiers in
  shell-scripts.toml, dockerfile-lite.toml and compose-lite.toml; amends ADR 0025 (scripts answer `--help`, its
  `# lenient:` waiver becomes an override).
- 2026-10-12: built (shelf-6q1.1-.8): size tiers deleted, `blueprint check --list`, scripts answer `--help`, facts and evidence
  in the report, one scoped `[[override]]` (old markers still honoured, each reported with its replacement), the
  classification in `[profile]`, ship-smoke/ship-updater and deploy-only compose policy, changed-file linting in the
  shelf. Consumers' changed-file recipe is shelf-6q1.9.
- 2026-11-05: the shelf itself no longer pins hadolint or dockerfmt (its Docker gate is gone, ADR 0027); the Dockerfile checkpoints above stay for consumer repos that have Dockerfiles, via blueprint's dockerfile profile.
- 2026-11-20: ADR 0027 (no repository has CI): no workflow is read, so `ships-image`, `deployed` and `scheduled-jobs` are classified by the agent, not detected; `ship-smoke` is gone and `ship-updater` applies once `ships-image` is classified; high-confidence `deployed` evidence no longer exists.
- 2026-11-28: amended by ADR 0027: the whole-repo run is `just check-all`, not CI. `blueprint init` writes the compose policy `policy/compose.rego` only for a deployed repo (nothing ran it in a consumer that deploys nothing).
- 2026-12-18: the verbs `init`, `check` and `plan` are gone (shelf-nbmm.119): bare `blueprint` audits, `blueprint apply --approve DIGEST` writes, `blueprint --list` lists the checkpoints.
