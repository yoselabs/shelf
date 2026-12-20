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

## Run 2 (2026-12-20)

Blueprint: shelf origin/main e6fe7791 (blueprint 0.43.13, includes bf6f5145 "delete the settings-base shim, name it in the rename map"). Target: scratch `git clone` of a2kay, then `checkout -B main origin/main` (74799311; the clone's default HEAD is the stale `bump-blueprint-0.27.0`, which lacks `settings_base` use). Real a2kay untouched. `mise trust --yes` on the scratch clone only (config read first: tool pins only). No hand edits to the clone; nothing committed there. Machine load average ~30 during the run (other gates), so seconds are upper-ish.

### Steps

| # | step | result | s |
|---|---|---|---|
| 1 | bare, `--project packages/blueprint` | `init: agent-doc templates unavailable: any-knowledge is missing from this environment`; plan + digest 4ff70ba62b43; exit 1 | 79 |
| 2 | `apply --approve 4ff70ba62b43` (same env) | exit 2, "every file is back"; nothing written. Stages: audit 10, plan 6, reconcile 0, write 0 | 17 |
| 3 | bare, `--project .` (shelf root, as runs 3-5) | digest 391dcc400ae1, exit 1, 117 pass / 8 fail / 18 not run; 14 reconcile-legacy rows, 4 fix rows, `blocked: shelf pins` | 55 |
| 4 | `apply --approve 391dcc400ae1` | applied, "29 rows left", gate red in snapshot. Stages: audit 143 (two audits), plan 26, reconcile 4, write 10, row fixes 48, render-with-pin 3, verify 1008 (one pass, check 949) | ~1260 |
| 5 | bare again | NOT converged: digest d2ddf6c542c3; plan lists the same 5 legacy parts again + 12 `docs/agents/*.md` "hand-written, never overwritten"; `git: 19 changed file(s)`; exit 1 | 55 |
| 6 | `apply --approve d2ddf6c542c3` (second apply) | refused, exit 2: `uncommitted changes in files it would overwrite: docs/agents/...`; status and diff md5 identical before/after (nothing written) | 44 |
| 7 | `just check` (bg, bare) | exit 1, 1200 s. Red: `repo:blueprint` (19 s), `frontend:frontend::lint` (7 s), `ui-browser` (2 s); backend:test passed in 650 s | 1200 |

Receipt: `.config/blueprint.receipt.toml` written (untracked), lists path, sha256, row, version=0.43.13, write=merged/created for ~25 files. Exit codes: bare 1 (rows fail), apply 2 on refusal, `just check` 1.
Wrote (step 4): `.claude/settings.json` (workspace-init hook + read-only allowlist), `.config/pre-commit-config.yaml` (hook entry), 12 `docs/agents/*.md`, `frontend/biome.json`, `justfile` (moved `import shell.just` above the others), `.config/blueprint/workspace-init`, `tools/check_dockerfile_pins.py`, receipt. NOT written: `backend/pyproject.toml`, `backend/uv.lock` (no pin move), `jobsdk/config.py` (no import edit; line 20 still `from settings_base import ...`).

### Direct answers

- Plan names the `settings_base` -> `layered_config.env` import edit? NO. It names the package rename (`settings-base -> layered-config`) in discovery only, and never in text. There is no `[renamed_imports]` table in this checkout (`shelf_sources.toml` has only `[renamed]` package names; `grep renamed_imports packages/blueprint/src` = 0 hits), and nothing rewrites imports.
- Names the pin move? NO. Row is `blocked: shelf pins: cannot be read: blocked entry backend/pyproject.toml:tool.uv.sources.a2effect.tag:dependency: shared shelf snapshot; blocked by unresolved decision backend/shelf-snapshot`. It blames `a2effect` (a healthy ready entry) and never names the entries that actually block. Found by calling `discover_snapshot` + `migration_snapshot.unsupported_reason`: the 3 `settings-base` rename entries (`tool.uv.sources.settings-base`, `.subdirectory`, `project.dependencies[46]`) are "not a dependency source tag edit to the target tag" (renames are discovered but never approvable, `migration_snapshot.py:unsupported_reason`), and `plan.py:build` then blocks every ready entry of the same decision id (all 49 tag edits). Result: a2kay stays on blueprint-v0.43.4 forever, with no message saying "settings-base was renamed layered-config: do this by hand".
- Dead `reads` globs (`backend/pyproject.toml:1060` `tools/**, contract/**, frontend/dist/*, deploy/Dockerfile`)? NOT handled or even reported by the plan or the audit. The "matches nothing" check (`gate_units.py:174`) fires only inside `gate test`, which runs the repo's PINNED engine (0.43.4, older), so `backend:test` passed (86/86 suites). The failure will appear only after the pin moves, which is blocked. Untestable end to end here.
- Apply seconds by stage: step 4 row above. Verify is 1008 of ~1260 s (80 %); one pass now, not two (earlier runs 4-5 had two).

### Defects

(a) Blueprint defects
1. Renames block the whole pin migration with a message that blames an innocent row. Fix: `blocked:` text must name the unsupported entries (settings-base) and the manual step; better, make rename entries approvable (key, subdirectory, requirement name edit are mechanical). Scenario: repo with 49 tag pins + one dependency on a renamed package -> plan must either rewrite all 50 edits or say "settings-base renamed layered-config: edit X, Y, Z then rerun"; assert text contains `settings-base`, not the first ready package.
2. No import rewrite for a renamed package. Fix: `[renamed_imports]` (old module -> new module, e.g. `settings_base` -> `layered_config.env`) in `shelf_sources.toml`, applied by the same migration over `*.py` (libcst or word-bounded); plan lists each file. Scenario: fixture consumer with `from settings_base import X`, rename map row, apply -> import becomes `from layered_config.env import X`, second plan empty.
3. Not converged (same as fda run 3): after a "successful" apply, bare plans the same 5 legacy parts and calls the freshly rendered `docs/agents/*.md` (header `rendered by blueprint gate render sha256=...`) "hand-written, never overwritten". Cause: apply renders with the pinned 0.43.4 engine's/format while the audit judges with main; and apply refuses a rerun on its own writes (exit 2 "uncommitted changes in files it would overwrite"). Fix: judge render with the engine that rendered, or bump the pin first; an apply's own receipt-listed files must not count as "uncommitted changes" (receipt sha256 equals file sha256 -> safe to overwrite). Scenario: apply, then plan must be empty and a second apply "nothing to write", exit 0.
4. `just check` is red from blueprint's own output: (i) `repo:blueprint` fails on the 12 docs above plus `gate.checkers-wired`: apply wrote `tools/check_dockerfile_pins.py` but no recipe `just check` reaches runs it. Fix: a generated checker must be wired by the same write (or not written); scenario: apply on a repo with a dockerfile -> `gate.checkers-wired` passes. (ii) `frontend::lint` red: row fix `stack.hidden-files` widened `frontend/biome.json` includes to `public/**`, `dist/**`, `components.json`, exposing `public/theme-init.js` warnings (`useArrowFunction`) under `--error-on-warnings`. Fix: apply must run the affected step before keeping a row fix, or leave the row as owner when the fix turns another step red. Apply's own verification reported the red gate but left the edit in place (no rollback).
5. Package-selection trap: `uv run --project packages/blueprint blueprint` (the path the task and `AGENTS` imply) lacks `any-knowledge`, so every write step dies with `agent-doc templates unavailable ... run uv sync --locked` (misleading: names a consumer-side command for a shelf-side env). `blueprint` declares no dependency on `any-knowledge` though `template.py` needs its data. Fix: declare the dependency (or package the templates in blueprint), scenario: `uv run --project packages/blueprint blueprint apply` on a fixture writes docs. Runs 3-5 used `--project <shelf root>`, which hides it.
6. Apply output: `audit` stage printed once as 143 s in the summary (two audits merged), the verify stage shows only `still running Ns` lines for 16 min; no reason for the snapshot check. Plan text prints no per-row "cannot apply" flag, so a blocked row and a ready row look alike at `Next:`.
7. Fresh scratch clone from a2kay's own `origin/HEAD` is the 79-commit-stale branch; the task's "main" differs. Not blueprint's fault but the proof harness must say which ref.

(b) Real consumer gaps the standard rightly reports
- `public/theme-init.js` lint warnings (a2kay frontend, visible once biome sees `public/**`); 4 owner rows (`tools.base-ui` Radix, `layout.service-structure`, `stack.hidden-files`, `stack.node.spelling`); agent rows `stack.tool-pins` (mise pins), `stack.python-uv.locked-parity` (pytest 9.2.0, pytest-cov 7.1.0); `ui-browser`: `error: unknown command 'test'` (`pnpm exec playwright test` in the recipe: playwright not installed in the clone's frontend env; needs `just install`, a clone-bootstrap step apply never ran).
- a2kay still imports `settings_base` (the shim package no longer exists in main), so once the pin moves a2kay's own import breaks until the consumer edits it: this is the gap (a)2 would close.

(c) Tooling artifacts
- `mise trust` on a fresh clone (done on scratch only). Machine load ~30 inflated every timing (backend:test 650 s vs ~90-105 s in earlier proofs). `ui-browser` red may be the unbootstrapped clone, not a defect.

### Verdict

NOT compliant, and worse than the dead-glob question: the upgrade cannot move the pin (rename entries unsupported, blame lands on a2effect), cannot rewrite `settings_base`, does not converge (plan re-lists 5 parts and 12 "hand-written" docs after its own apply; second apply refused, exit 2), and leaves `just check` red (3 steps) through its own writes. What worked: read-only bare plan, digest in text, receipt file, 1-pass verify, rollback on the failed first apply (step 2), idempotence of the refused second apply (nothing written).
