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

## Run 6 (ogy, 2026-12-20)

Blueprint under test: shelf origin/main e6fe7791 (engine 0.43.13). Target: fresh `git clone` of ogy main (3b1d2632, pinned blueprint-v0.43.0, no legacy-header run-1 state at pin level but 13 legacy parts on disk) into scratchpad `ogy-run2`; real ogy untouched, nothing in the clone edited by hand. `mise trust` on the clone's `.config/mise.toml` only (tool pins only). Detected: python-uv, node (ui), shell (10 scripts); services `.` and `ui`; git clean.

Two engine environments were used, because the prescribed one cannot apply:
- Lean = `uv run --offline --project packages/blueprint blueprint` (as briefed). Audit 10 s.
- Full = `uv run --offline --project . blueprint` (the shelf workspace root, as in runs 4/5). Audit 75-158 s.

### Steps

| # | step | seconds | result |
|---|---|---|---|
| 1 | bare, lean | 25 | rc 1, 5.5 KB. Plan: 4 row fixes + `blocked: shelf pins`. Digest ffbf3fe48cf5 (stable on a 2nd bare, 31 s). No legacy reconciles listed |
| 2 | apply --approve ffbf.., lean | 22 | rc 2: `agent-doc templates unavailable: any-knowledge is missing from this environment; run uv sync --locked and invoke uv run blueprint through the repo's pinned environment`. Nothing written (clean rollback) |
| 3 | apply --approve ffbf.., full | 180 | rc 2: `the plan changed since it was read (you approved ffbf3fe48cf5, it is now 5ec5db922514)`. Nothing written |
| 4 | bare, full | 77 | digest 5ec5db922514, 37 KB. Plan now adds 13 legacy-part reconciles (base/python .just, step-inputs.toml, 10 docs/agents) |
| 5 | apply --approve 5ec5.., full | ~1000 (audit 190, plan 44, reconcile 5, write 13, row fixes 31, render 2, verify 569) | rc 1 "applied, 25 rows left; the fresh clone's gate is red". Wrote 15 modified + `.config/blueprint.receipt.toml` + `workspace-init`. Verify = one working-tree snapshot pass (533 s, fail: `ui::lint`) plus a re-audit/plan (116+25 s). Post-apply digest f18360e528d8 |
| 6 | bare again, full | 161 | NOT converged: plan again lists "the justfile parts", 3 legacy reconciles (base.just, python.just, step-inputs.toml, health.md) and 12 docs/agents as `would change: hand-written, never overwritten`. Digest f18360e528d8, 12.7 KB |
| 7 | apply again, full | 91 | rc 2, nothing written (porcelain md5 identical): `uncommitted changes in files it would overwrite: docs/agents/...; commit or stash them, then run blueprint apply --approve f18360e528d8 again`. Names the fix, but committing in the proof clone was out of bounds |
| 8 | `just check` in clone | >330 (still running docs/test at write-up; gate runs on after failures) | RED: `ui:ui::lint` FAIL 2 s and `repo:blueprint` FAIL 18 s (106/130 passing); other steps green so far |

Receipt `.config/blueprint.receipt.toml` was written; its sha256 for `.config/blueprint/base.just` (d68c0312...) does NOT match the file on disk (954c35b0..., byte-identical to git HEAD). Digest was stable inside one environment, not across them (ffbf.. lean, 5ec5.. full, f183.. after apply).

### Specific checks

| check | outcome |
|---|---|
| argparse-mcp removal with a named fix | Discovery (`shelf_discovery.discover`) knows it: two blocked `decision` entries (`tool.uv.sources.argparse-mcp.tag`, `project.dependencies[2]`) saying "removed at 0.32.0 (use verbs); replacement suggestion does not authorize an API migration". The PLAN never prints them: it prints only `blocked: shelf pins: ... any-knowledge.tag:dependency: shared shelf snapshot; blocked by unresolved decision ./shelf-snapshot`. `argparse` appears 0 times in plan output. Fix NOT named (D3) |
| legacy headers reconciled | Yes in step 5 (13 "reconciled legacy part" lines), but undone, see D2. Not even planned in the lean env (D1) |
| settings_base / settings-base | Rename map (`shelf_sources.toml [renamed]`) has `settings-base = "layered-config"` and the 4 pyproject rewrites are proposed. Nothing names the import rename: `src/ogy/config.py:13` is `from settings_base import resolve_config_path`; `layered_config.env` appears nowhere in the engine (D6) |
| node (ui) and shell stacks | Detected correctly (ui/package.json; 10 shell files). `ui::lint` red because of the engine's own fix (D4) |
| receipt file | Written, but records hashes of files later overwritten (D2) |
| seconds per stage | in table; verify 569 s of ~1000 s; audit 8 s to 190 s depending on environment |

### Defects

| id | class | what | generic fix | failing scenario sketch |
|---|---|---|---|---|
| D1 | a | Engine from `packages/blueprint` alone cannot render agent docs (`any-knowledge` is data, not a dependency). Bare plan there omits 13 legacy reconciles and every doc row, prints a green-looking 4-row plan with a digest, and apply then refuses. The message tells you to `uv sync` in "the repo's pinned environment", which is wrong advice for a shelf-run engine | Make `any-knowledge` a hard dependency of the blueprint package (or have bare fail loud with the same message), so plan and apply read the same template set | Given blueprint installed alone, when `blueprint --repo X` runs, then the exit/plan names the missing templates, never a digest |
| D2 | a | Apply renders with the repo's PINNED blueprint (v0.43.0) after writing with the target engine. The pin move was blocked (D3), so the old engine silently overwrote the new `.just` parts, AGENTS.md block, and re-stamped docs/agents; the receipt lists hashes that are not on disk; apply says "applied". Re-plan then wants the same writes (never converges; 12 docs flip to "hand-written, never overwritten") | Skip the pinned render when the pin did not move, or render with the target engine; verify the receipt hashes against disk before reporting "applied" | Given a blocked pin move, when apply finishes, then `blueprint` bare is empty of render rows and every receipt hash equals the file hash |
| D3 | a | One blocked entry (argparse-mcp, a real API-migration decision) blocks the whole shared-snapshot pin move for 30 packages, and the plan names the wrong subject (`any-knowledge ... ./shelf-snapshot`) instead of argparse-mcp, and no fix (use `verbs`; drop the dependency or waive) | Print the blocked decision entry itself with its reason and the replacement; and let apply say whether the rest can move without it | Given argparse-mcp in pyproject, when bare runs, then the plan text contains `argparse-mcp` and `verbs` |
| D4 | a | Fix `stack.hidden-files` writes `ui/biome.json` `files.includes` as one long line (also prepends `tests/**`, widening scope), which the repo's own `biome ci` rejects ("File content differs from formatting output"). The engine's fix breaks the gate it is verified by | Write fixed JSON in the formatter's own style (run the stack's formatter on a file the fix touched) | Given a long includes array, when the fix applies, then `biome ci` passes on the result |
| D5 | a | Verify reports `ui::lint` failure with a log path in a temp snapshot that is deleted by the time the message is printed (`.../blueprint-snapshot-n1lb3w46/.git/gate-logs/...`: No such file) | Copy the failing step's log under the repo's `.git/gate-logs` or print its tail | Given a red verify, when the report prints a log path, then the path exists |
| D6 | a | Package rename is applied to pyproject only; the import rename (`settings_base` to `layered_config`, and which symbol, e.g. `layered_config.env`) is not in the rename map, so ogy's `src/ogy/config.py` stays broken | Add the module and symbol map to `[renamed]` and list affected import sites as agent rows | Given `from settings_base import x`, when bare runs, then an agent row names the file, line and new import |
| D7 | a | Apply's own verification lists failures bare does not (hooks-installed, backlog.sync-remote, exceptions-confirmed with 4 non-owner waivers, `tools.base-ui`, `stack.tool-pins`, `locked-parity`): 9 failing/12 failures vs bare's 6 | Same row set for both (already D3 of run 5) | n/a |
| D8 | a | Digest depends on the engine's environment (ffbf vs 5ec5 for the same repo); approving in one and applying in another refuses | Fold the template-set/engine identity into the printed digest header or refuse bare in a degraded env (D1) | covered by D1 |
| D9 | a | Verify takes 569 s of ~1000 s; apply total far over any agent timeout, no output between stage lines (only "still running"). Bare is 25 s to 160 s depending on environment | Print the reason and run once (run 4 D1 / run 5 D2 still open) | n/a |
| D10 | b | Owner rows left: `tools.base-ui` (Radix), `layout.service-structure` (src/ogy 148 files, tests 98, tools/), `stack.hidden-files` allow.toml reasons, `stack.tool-pins`, `locked-parity`, non-owner waiver `decided_by` x4, `gate.hooks-installed`, `backlog.sync-remote` | consumer work, rightly reported | n/a |
| D11 | c | Gate keeps running its tests (>330 s) after two reds; lean env audit time and `uv` build of 50 workspace packages (offline) are smoke artifacts | n/a | n/a |

### Verdict

NOT compliant. The one-command flow did not converge: after apply the plan is non-empty (not only owner rows), the receipt is false against disk, `just check` is red on a file the engine itself wrote (D4), and the pin move stays blocked by argparse-mcp with the wrong subject named (D3). Run 1's legacy-header refusal is fixed (13 parts reconciled, no abort), and the lean-environment hole (D1) is new. Top fix order: D2, D3, D4, D1, D6.
