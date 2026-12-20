# Blueprint reflection: what is bad, what is good, what to build where

Written 2026-12-20 by the agent that ran the blueprint-next work for three weeks (epic `shelf-nbmm`), at the owner's request: "reflect on experience how you worked with Blueprint. Which things are bad, which things are far from bad, what would be helpful. Assess what we need to build in Shelf, what we need to build in Blueprint, what we need to move from Blueprint to Shelf, what we need to rework, what is missing."

Constitution (owner, same day): a failure when applying blueprint to another project is a blueprint defect; no shortcuts, no temporary paths. This file is the running list of what that rule found. Numbers cite the evidence docs beside it; a claim with no cite is my judgment, marked `judgment`.

## 1. What is bad (ranked by cost to a consumer or an agent)

| # | problem | evidence | cost |
|---|---|---|---|
| 1 | Work is not released. 176 blueprint commits sit after the last tag (`blueprint-v0.43.13`); consumers pin by tag, so none of the fixes reach fda, ogy, a2kay. Every proof ran main's engine, never an installable one. | owner-decisions N1 | the proof proves something nobody can install |
| 2 | The release runbook is 7 manual steps (check-all, corpus_diff, consumer_smoke, bump, emit, PR, tag) and its guards fail for reasons unrelated to the release: the smoke could not model a removed package (settings-base), then a consumer's dead globs, then path sources. | `docs/runbooks/release-blueprint.md`; the smoke runs of 2026-12-20 | a release needs an agent plus hours of debugging |
| 3 | Gate feedback loop is 8 to 15 minutes and rules show one at a time. One batch of work failed the full gate five times for five different arch rules (private-name collision, 400-line cap, repo-reads map, stale allow entry, outdated fixture); the arch scans live inside the 478 s `test` step, so the failure arrives last. | gate logs 2026-12-20; bead `.61` | each rule costs a gate round; agents cannot see the rules before the gate |
| 4 | Apply is slow and opaque: 636 to 1379 s, most of it verify (clean clone, twice). D17 fixes the pass count; the time per stage is still not shown while it runs. | proof runs 3 to 5; agent-qol | the owner and agents wait without a signal |
| 5 | A consumer on a pin cannot hear about a fix: the pinned engine judges (D19), so a fix ships only through a tag plus a pin bump plus an apply. Defect-found to consumer-green crosses a release, an upgrade and an owner step. | N1, N2 | latency is days |
| 6 | First run on a clean machine fails before blueprint starts: mise's install is undocumented, shims are not on PATH, shellcheck is not pinned though three messages say "run just tools", `bd bootstrap` against an unreachable origin exits 0 with an empty tracker. | clean-room.md | the documented onboarding cannot run |
| 7 | Agents pay tokens for the standard: `blueprint --list` ~21k tokens, the "read in this order" docs ~10k, a whole red-gate log ~9k, SKILL.md twice. | token-waste.md | every session |
| 8 | Owner decisions pile up: 45 cards for one epic; no flow records an answer to the right bead; `yes` meant different things on different cards. | human-qol.md H1; owner-decisions.md | decisions wait for a person who sleeps |
| 9 | Consumers still carry scripts the standard should own: fda's `guard.py` (302 lines), `step-inputs.toml` (103 lines, a legacy blocker in 3 repos), hook entries that drift (`--frozen` lost). | consumer-scripts.md | every consumer re-learns the same gap |
| 10 | Blueprint is large (22,683 source lines measured on the fda clone; `judgment`: far more than a standard renderer needs): engine, data, CLI, plan protocol, transaction, receipts, release tooling in one package. Size caps force splits, not boundaries. | pyproject-generation.md | change risk, slow gate, hard to own |

## 2. What is good (keep, do not touch)

- The plan/digest/approve/apply protocol: read-only plan, a digest the owner approves, one transaction on apply that restores every file on failure (proof run 4: `uv lock` failed, every file restored).
- `blueprint relay` (a failed row as bead text) and `blueprint classify`: they turn a consumer's surprise into a bead without a human typing.
- Receipts (`.172`): generated vs merged vs hand-set lines per file, so "how much is inherited" is a measurement.
- The pinned-engine render (D19): the engine that renders judges; it ended the non-convergence of run 3.
- Rows with a check and a fix, and the rule that a repo gap is a row defect. It found the real defects this month (legacy parts, hook entry, empty globs, one-stack layout).
- One gate per tree via receipts; typecheck scoped to changed packages.
- The evidence habit: every claim in a doc with a run behind it.

## 3. What is missing

1. A fast pre-flight for agents: the cheap static and arch steps (ruff, size, name collisions, repo-reads, scan rules) as one 60-second recipe an agent runs before reporting, so a rule never costs a full gate round. Bead `.61` moves the scans out of pytest; the missing part is the recipe agents are told to run.
2. Migration of removed or renamed things as data, not code: rename map with import mapping (done 2026-12-20 as `[renamed_imports]`), and the same for removed verbs.
3. A release that is one command with the guards inside it (check-all, corpus, smoke, bump, tag), fixed once and runnable by an agent.
4. A dev-experience layer (hot reload, per-worktree ports, the frontend always handed its own backend's port): see `dev-experience.md` when it lands. Nothing in shelf or blueprint covers it today.
5. A decision recorder: one page of cards, a safe batch `yes`, answers filed verbatim to the right bead (human-qol H1; extends the task-loop `tl ask` store).
6. A doctor for the clean room: `blueprint doctor` naming each missing prerequisite with its fix command (clean-room.md).
7. Progress lines for long runs (apply stage seconds while running; gate step names).

## 4. Build in shelf (generic substrate, `any-<domain>`, ADR 0006 and 0015)

Extract the thing the domain has. Each is inside blueprint or task-loop today (`judgment`: read each module before extracting):

| candidate | what it is | where it is now |
|---|---|---|
| `any-transaction` | a write set restored whole on failure | `apply_transaction.py` |
| `any-plan` | plan, digest, approve, apply protocol for a tool that edits files | `status.py`, digest code, `apply_write.py` |
| `any-receipt` | content hash plus provenance of generated files | `receipt*.py` |
| `any-pinned-run` | run a tool at a repo's pinned version, fallback named | `pinned_render.py` |
| `any-ports` (name set by `dev-experience.md`) | per-worktree port leases, free-port search, a registry of what runs where | nothing; builds on `any_lease` |
| `any-decision` | typed owner answers recorded verbatim to a tracker item | task-loop `tl ask`, vendored |
| `any-release` | tag-per-package release with guards | `tools/release_blueprint`, `dev/release.py` |

## 5. Build in blueprint (the standard itself)

- Rows and recipes: a `dev` recipe part for python+node stacks; a row that fails when committed config hard-codes a dev port; a `blueprint gate run` verb that replaces fda's `guard.py` (consumer-scripts ranked it first, about 360 lines).
- `step-inputs` defaults inside gate-runner (removes the legacy blocker in 3 repos).
- The agent pre-flight recipe (3.1) rendered into every consumer.
- `blueprint doctor` (3.6), `--brief`, one exit-code table, `Next:` naming the exact command (agent-qol, context-aware-cli).

## 6. Move from blueprint to shelf

Everything in section 4 whose "where it is now" is blueprint. Rule: a module moves when it knows nothing of rows, stacks or consumers (`judgment`: apply_transaction, receipts, pinned_render pass; plan and digest need a read first). Moving shrinks blueprint, gives each piece its own contract tests, and lets a2kay or the board reuse it. Move a module in the moment it is next touched, not in one big move (constitution Article VI).

## 7. Rework

- The release path (1.2, 3.3): one verb, guards that model renames and removals, a corpus that is data.
- The gate order: arch and scan steps before the long test step; step names printed while running.
- Owner rows: render each as a card (context, options, selected, what `yes` means) instead of a bare finding.
- The proof method: stop proving on an unreleased engine; a proof is a run of the release candidate in a worktree of the real repo.

## 8. Lessons from working with it

- Every defect this month was found by running blueprint on a real repo, not by reading it. Keep real-repo runs on the loop: after each release candidate, fda, ogy and a2kay, each in its own worktree.
- Agents that cannot run the gate hand back work that fails it. Give them the pre-flight (3.1) or a gate slot.
- A consumer-visible change needs its consumer proof before it is called done; "tests pass" was true for every red-gated branch of 2026-12-20.
- Decision cards worked once the options and the meaning of `yes` were explicit. Make that the product (3.5).

## 9. Candidate beads

1. Agent pre-flight recipe (`just preflight`) and arch scans before the test step (`.61`).
2. One-command blueprint release with the guards inside; consumer_smoke follows renames (branch in flight).
3. `blueprint gate run` replacing hand-written run guards.
4. step-inputs defaults inside gate-runner.
5. `blueprint doctor` and the documented mise bootstrap.
6. Progress lines for apply and gate.
7. Dev experience: `any-ports`, a `dev` recipe and rows (design in `dev-experience.md`).
8. Decision recorder (`any-decision`) and owner-row cards.
9. Extraction pass: `any-transaction`, `any-receipt`, `any-pinned-run`, `any-plan` (read each module first; extract when next touched).
