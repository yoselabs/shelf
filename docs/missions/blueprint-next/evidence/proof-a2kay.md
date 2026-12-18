# Proof: a2kay one-command upgrade (2026-12-18)

Blueprint under test: shelf origin/main 50c2043e (`blueprint-v0.43.13`), run `uv run --offline blueprint ... --repo <clone>`.
Target: `/Users/iorlas/Workspaces/a2kay` via scratch `git clone --no-hardlinks` (a2kay itself untouched).
Both states judged: **branch** `bump-blueprint-0.27.0` (a2kay's checked-out/origin HEAD) and **main** (`origin/main`, 79 commits ahead, branch has 2 not on main). Main is the primary one.

## Verdict: ❌ not compliant after one run

One run (steps 1-2) refuses on both branch and main. Only after a manual reconcile pass (outside the "one command" promise) did a second apply write, and even then the repo is not green.

## Record

### Main
1. `blueprint --repo main-clone`: `State: stale`; Detected: python-uv, compose, dockerfile, node; `git: clean`; `needs: ... this repo has no pyproject.toml, so just check fails with No module named gate_runner until a pyproject.toml pins blueprint and gate-runner at blueprint-v0.43.13`. Plan: would write justfile parts, recipe files, shelf pins to v0.43.13 (migration 246ec59b3ae6df67); 4 legacy parts + 9 legacy-header docs/agents files listed as "would change ... legacy ..., cannot tell an edit from an update; reconcile then render"; auto 1, agent 3, owner 4. `Not run: 114 pass, 8 fail, 18 not run`. `Next: blueprint apply --approve 17a0db748a73`. Exit 1, 68 s.
2. `blueprint apply --repo main-clone --approve 17a0db748a73`: exit 2, zero files written:
   `upgrade: cannot write agent doc docs/agents/architecture.md: legacy header, cannot tell an edit from an update; reconcile then render; upgrade files restored in reverse write order; ; patch=0.005s`
   `blueprint gate render --check` gives the same single-file refusal.
   The Plan said "would change" for 13 such files, the apply refuses on the first; the plan is not honest about what apply can do.

### Branch (`bump-blueprint-0.27.0`)
1. bare: `State: stale`; row `would change: shelf pins: cannot be read: blocked entry backend/pyproject.toml:tool.uv.sources.a2effect.tag:dependency: shared shelf snapshot; blocked by unresolved decision backend/shelf-snapshot`; `Not run: 101 pass, 21 fail`; digest f8e18374f74a.
2. apply: exit 2, `init: cannot write rendered parts:` base/generated/images/node.just each `legacy part, cannot tell an edit from an update; reconcile then render`. Zero files written.

### Supplementary: manual reconcile on main (scratch clone only)
Followed the message's own hint: `git rm` the 4 legacy parts (base/generated/shell.just, step-inputs.toml) and 9 legacy docs/agents files, committed in the scratch clone, then:
- bare: `State: stale`, digest 15ebf9d59b03, `Not run: 94 pass, 17 fail, 29 not run`.
- `apply --approve 15ebf9d59b03`: succeeded, ~6.5 min wall. Stages (clean-clone check) `stage check: fail 0s` twice; wrote 25 files incl. `backend/pyproject.toml`, `backend/uv.lock`, AGENTS.md, 9 regenerated docs, justfile parts; `verification: 103 passing, 22 failing, 3 not set up, 10 not checked; 27 failure(s)`; **last line** `apply: wrote tools/check_dockerfile_pins.py` printed after the verify stage, then a final `State: current` block.
3. bare again (after apply finished): `State: current`, `Next: nothing to write`, no files changed. But `Not run: 96 pass, 16 fail, 28 not run (10 could not check)`, exit 1; Plan still lists agent (3) and owner (12) items, and the `needs:` line still says no pyproject.toml.
4. `blueprint apply` with no flag: argparse error `--approve is required` (exit 2). `blueprint --json` has `digest` 495434c1f6eb though text prints none. `apply --approve 495434c1f6eb`: `apply: nothing to write`, zero files changed (`git status --porcelain` identical before/after), 68 s.
5. `just check` in clone: fails immediately, `mise ERROR Config files in .../.config/mise.toml are not trusted. Trust them with mise trust` (exit 1). Trusting is the owner's yes, so not run; no installs attempted.

## Blockers
| # | Blocker | Who |
|---|---|---|
| 1 | Legacy-header docs and parts (pre-0.37 renders) refuse apply; the engine cannot tell edit from update | agent can reconcile (delete + rerender); the engine should adopt, not refuse. Not an owner decision unless a file was hand-edited |
| 2 | Branch: shelf pins unreadable, `backend/shelf-snapshot` unresolved decision | owner |
| 3 | `mise trust` for `.config/mise.toml` | owner |
| 4 | `needs: no root pyproject.toml pins blueprint and gate-runner` persists after apply (rendered justfile uses `--project backend`, yet the check still says missing) | engine defect or layout decision |
| 5 | 12 owner rows: Radix vs Base UI, service-structure, hidden-files, 9 node `unproven-standard` gate steps (biome, tsc, knip, depcruise, vitest, typos...) | owner/agent |
| 6 | `stack.python-uv.locked-parity`: pin pytest 9.2.0 / pytest-cov 7.1.0 or record an override | agent |

## Defects and confusing messages
- `packages/blueprint/src/blueprint/agents_docs.py:192-201` (`_require_legacy_reconciled`) / `:28` (`_LEGACY_DRIFT`): one legacy file aborts the whole upgrade; the refusal names only the first file, the Plan lists all as "would change". The mandated "one run" fails here for any consumer on a pre-hash render.
- Plan vs apply disagree: Plan says "would write" for rows that apply then refuses (`status.py` plan rows vs `agents_docs.preflight`).
- `status.py:128`: `Next: nothing to write` prints no digest while `apply` requires `--approve` (`__main__.py:58`, `required=True`); the digest exists only in `--json`. README says an approved empty plan is a no-op, but a user cannot learn the digest from text output.
- State `current` while exit 1, 16 failing, 12 owner items and a `needs:` line saying `just check` cannot run: "current" reads as "done".
- Apply wrote `tools/check_dockerfile_pins.py` as its last line after the verify stage and the output buffered until exit; apply took ~6.5 min with no progress output (the harness backgrounded it at 120 s). A bare run started meanwhile read a half-written tree and showed a different plan (`State: stale`, digest 2513ba81e3ac, then 495434c1f6eb): no lock against concurrent runs.
- `stage check: fail 0s` appears twice in apply output with no reason shown.
- Apply output ends with `forecast unavailable` and raw Python dict `verification: {...}`.
- Branch: the `shelf pins: cannot be read ... blocked by unresolved decision backend/shelf-snapshot` message gives no command to resolve it.

Scratch clones kept (not compliant): `/private/tmp/claude-501/s/537870352623/scratchpad/proof-a2kay/{a2kay-clone,a2kay-branch}`.
