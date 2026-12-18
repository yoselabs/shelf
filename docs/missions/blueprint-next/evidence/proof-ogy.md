# Proof: ogy upgrade in one run (2026-12-18)

Blueprint under test: origin/main 50c2043e. Target: ogy (main, clean, pinned blueprint-v0.43.0), scratch clone only; ogy itself untouched.

Verdict: NOT compliant after one run. The one-command flow wrote nothing and refused.

## Steps

| # | command | result |
|---|---|---|
| 1 | `blueprint --repo <clone>` | exit 1, took over 2 min. `State: stale`. Detected: python-uv, node (ui), shell; services `.` and `ui`; git clean. DIGEST `a57417c5cffb`. Not run: 108 pass, 7 fail, 26 not run |
| 2 | `blueprint apply --repo <clone> --approve a57417c5cffb` | exit 2 after 2:01: `init: cannot write agent doc docs/agents/architecture.md: legacy header, cannot tell an edit from an update; reconcile then render`. Nothing written (`git status --porcelain` empty) |
| 3 | bare `blueprint` again | still `State: stale`, same digest `a57417c5cffb` |
| 4 | apply again | not meaningful: step 2 wrote zero files, same refusal expected |
| 5 | `just check` in clone | skipped: repo not brought to current; clone's `.config/mise.toml` is untrusted (`mise trust` is the owner's yes) and `blueprint gate render --check` fails on it |

## Plan content (step 1)

- Legacy-header parts the engine will not overwrite: `.config/blueprint/base.just`, `step-inputs.toml`, 11 `docs/agents/*.md` (constitution, working-with-agents, gate, testing, architecture, issue-tracker, domain, python, shell, health ...).
- Drifted: node.just, modules/ui.just, guards.just, python.just, shell.just, AGENTS.md managed block; missing `workspace-init`.
- `shelf pins: cannot be read: blocked entry pyproject.toml:tool.uv.sources.argparse-mcp.tag: argparse-mcp was removed at 0.32.0 (use verbs)`.
- auto 1 (workspace-init hook), agent 3 (gate.recipe-calls, hooks.entry-is-the-recipe, locked-parity import-linter==2.17), owner 3 (tools.base-ui Radix, layout.service-structure, stack.hidden-files).

## Blockers

1. Legacy headers (docs/agents/*, base.just, step-inputs.toml): the plan lists them as "would change" and the digest approves them, but apply aborts on the first one. Fix path is manual (delete part, `gate render`), documented only in the README. Agent-doable, not an owner decision. Defect: `packages/blueprint/src/blueprint/agents_docs.py:199` (`_require_legacy_reconciled`) raises, and the plan shows no way to auto-adopt; the first refusal names only one file, hiding the other ~12.
2. Pin move blocked: `argparse-mcp` source removed at 0.32.0 needs a migration to `verbs`. Owner/agent API migration; plan prints "would change: shelf pins: cannot be read", which reads as a change, not a blocker.
3. Owner decisions: Radix to Base UI (or waiver), service-structure, hidden-files; mise trust of the config.

## Defects and confusion

- Plan approves what apply then refuses: digest accepted, exit 2, zero progress (agents_docs.py:199).
- Plan lines say "would change" for items that cannot change in this run (legacy parts, pins). No "blocked" class, so the Plan overpromises.
- Bare `blueprint` takes over 2 min on a small repo; exceeds the 120s default timeout of the harness, no progress output.
- Bare exit 1 and apply exit 2 differ with no message tying them.
- Mise untrusted config in a fresh clone makes `blueprint gate render` fail with raw mise errors, not a blueprint message.
