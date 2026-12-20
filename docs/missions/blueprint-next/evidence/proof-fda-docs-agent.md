# Proof: one-command upgrade of fda-docs-agent (2026-12-18)

Blueprint under test: origin/main 50c2043e (target pin `blueprint-v0.43.13`). Run as `uv run --offline blueprint ... --repo <clone>`.
Real repo `/Users/iorlas/Workspaces/fda-docs-agent` never written. Scratch clone `.../scratchpad/proof-fda/fda-clone` (`git clone --no-hardlinks`, HEAD 5d8147f).
The real repo's dirty files are NOT in the clone: 1 staged `skill/sds-changes-review/VERSION` (M) and 3 untracked `demo/edge/tmp*/` dirs. Clone was clean (0 porcelain lines).

## Verdict: ❌ not compliant after one run

One run (step 2) refused with exit 2 and wrote nothing. A hand step (delete 3 legacy parts, commit) was needed before apply succeeded; even then the gate does not run and bare blueprint still fails 13 rows.

## Steps

### 1. `blueprint --repo <clone>` (exit code not captured)
- `State: stale`
- Detected: python-uv (backend/), node (frontend/), git clean, 9 exceptions.
- Detected `needs:` line: "this repo has no pyproject.toml, so `just check` fails with `No module named gate_runner`" (false, see D1).
- Plan: write justfile parts; pins to blueprint-v0.43.13 (migration 31daa40d53bdd1c9); "would change" base.just, shell.just, step-inputs.toml ("legacy part, cannot tell an edit from an update; reconcile then render"); node.just, modules/frontend.just, guards.just, python.just "differs from what the blueprint renders"; workspace-init missing. auto 1, agent 2, owner 2.
- Not run: `100 pass, 5 fail, 25 not run (17 audit-only, 6 no standard, 2 waiver)`
- `Next: blueprint apply --approve f95a48902d70`

### 2. `blueprint apply --repo <clone> --approve f95a48902d70`
- Exit 2. `upgrade: cannot write rendered parts:` base.just, shell.just, step-inputs.toml legacy ... `upgrade files restored in reverse write order`. Clone unchanged (porcelain empty).
- Blocker B1 (agent/owner hand step): reconcile legacy parts: delete them, rerun render. Custom recipes move to the repo's own justfile.

### 2b. Manual reconcile (outside the one-command claim)
- `git rm` base.just shell.just step-inputs.toml in clone, commit (scratch).
- Bare `blueprint`: still `stale`; plan now "base.just: missing", step-inputs.toml missing; auto 2 (adds `gate.just-minimum-version`), agent 2, owner 11; `Not run: 78 pass, 15 fail ...`; `Next: blueprint apply --approve 3effae92420a`.
- `apply --approve 3effae92420a`: exit 0 after ~51 s total. Output ran two "stage ... check: fail 0s" blocks (clean-clone stages: clone, mise trust, mise install, uv sync, bd bootstrap pass; check fails), then `wrote` base.just, guards.just, modules/frontend.just, node.just, python.just, step-inputs.toml, workspace-init, backend/pyproject.toml, backend/uv.lock; `verification: ... 'failing': 16 ... 18 failure(s)`; last line `apply: wrote nothing` (contradicts the writes, D3).
- Porcelain after: 9 lines (4 M, 5 new/modified incl. untracked base.just, step-inputs.toml, workspace-init).

### 3. Bare `blueprint` again
- `State: current`, `Plan: nothing to write`, `Next: nothing to write`.
- But still `Not run: 81 pass, 13 fail, 35 not run`. Still listed: auto `agents.workspace-init-hook` (SessionStart hook NOT written to `.claude/settings.json`, apply did not do the auto item), agent `gate.one-command`, `hooks.entry-is-the-recipe`, owner 10 (node `unproven-standard` x8: biome, tsc, knip, depcruise, node_audit, vite build, --emptyOutDir; `layout.service-structure`; `stack.hidden-files`).
- Detected `needs:` line still claims no pyproject.toml (D1).

### 4. Apply again
- `apply --approve 000` : `the plan changed since it was read (you approved 000, it is now 495434c1f6eb)`. With the new digest: `apply: nothing to write`. Porcelain md5 identical before and after: ZERO files written. ✅ idempotent.

### 5. Gate: `just check` in clone
- Fails at once: `mise ERROR Config files in .../.config/mise.toml are not trusted. Trust them with mise trust`. Blueprint rule: mise trust is the owner's yes, so I stopped. Not run further. Bare blueprint also lists `gate.one-command` failing, so the gate is not proven green anyway.

## Blockers
- B1 (agent): legacy parts base.just/shell.just/step-inputs.toml block apply (exit 2). Blueprint knows the fix (delete, render) but does not do it.
- B2 (owner decision): `mise trust` for the repo before `just check` can run.
- B3 (owner decision): node stack standards unproven: frontend gate never runs biome ci, tsc, knip, depcruise, node_audit, vite build. Wire into `just check` or declare waivers.
- B4 (owner): `layout.service-structure` (src/ layout), `stack.hidden-files` allow.toml.
- B5 (agent/engine): auto SessionStart workspace-init hook not written by apply (see D4); `gate.one-command` and `hooks.entry-is-the-recipe` need agent work.

## Defects (blueprint source)
- D1: false `needs:` line "no pyproject.toml ... `No module named gate_runner`". Rendered gate uses `uv run --project backend python -m gate_runner` (base.just:17, 27, 49), and backend/pyproject.toml exists. The detector assumes a root pyproject. Source: grep `gate_runner` in packages/blueprint/src (detect/needs text).
- D2: Plan promises the upgrade ("would write ... Next: apply --approve") but apply is certain to refuse for legacy parts. Plan lists the same refusal as "would change"; it should say "blocked: reconcile first" and State/Next should not offer an apply that exits 2. Message source: packages/blueprint/src/blueprint/rendered_header.py:77 (`legacy part, cannot tell an edit from an update`). Headered files (base.just has a "Rendered by ... never edit" header, but no hash) are still called "legacy"; the message does not say which of the six shebang bases it failed to match.
- D3: successful apply prints `wrote ...` x9 then `apply: wrote nothing`. Contradictory (and `forecast unavailable`, `verification: ... 18 failure(s)` with no pass/fail exit effect). Source: apply output summary, not located.
- D4: apply's plan lists auto items (`agents.workspace-init-hook`, `gate.just-minimum-version`) but only the files; the hook remains pending after apply while State says `current`. "current" with 13 failing rows and an unresolved auto item is misleading.
- D5: the pre-reconcile plan did not predict the extra auto item `gate.just-minimum-version` and extra owner items (11 vs 2): the first plan hid rows behind the refusal (rows differ: 100 pass -> 78 pass).
- D6: apply ran a clean-clone verify twice (two stage blocks), 29.5 s of the 51 s; both end `stage check: fail 0s`, 0 s means the check never ran (likely mise trust, same cause as step 5) with no message saying so.

## Not done
- Scratch clone kept (verdict not compliant). Path: /private/tmp/claude-501/s/537870352623/scratchpad/proof-fda/fda-clone.

## Run 5 (2026-12-19)

Blueprint: shelf origin/main 011366219382 (PR 544). Fresh `git clone --no-hardlinks` of fda-docs-agent HEAD 3ba15e1 into scratchpad `proof5-a`; real repo untouched. Launcher: `sh skills/blueprint/trust-first uv run blueprint`.
Owner decision used: `mise trust --yes` on the clone only.

| step | result | wall |
|---|---|---|
| 1 bare | State stale; plan: parts, 4 legacy reconciles, pins, 3 row fixes (hooks.entry-is-the-recipe, agents.workspace-init-hook, agents.read-only-allowlist); owner 3; `106 pass, 3 fail, 19 not run`; digest f3a4dab6f4c1; exit 1 | 46 s |
| 2 apply --approve f3a4dab6f4c1 | wrote 9 files, 4 legacy parts reconciled (shell.just deleted), 3 row fixes applied, rendered with pin; exit 1 (3 owner rows still fail) | 636 s |
| 3 bare | State failing, plan "nothing to write", owner 3; `106 pass, 3 fail`; gate.recipe-calls and hooks.entry-is-the-recipe gone | 11 s |
| 4 apply again | `nothing to write`; porcelain md5 and content hash identical before/after | 11 s |
| 5 `just check` (bg, bare) | exit 0; 16 ok 1 skipped, gate 105 s (backend:test 105 s) | ~110 s |

Step 2 stage seconds: audit 41, plan 12, reconcile legacy parts 10, shelf pins 11, write files 9, row fixes 10, render 1, verify 541. Verify = two passes (clone: clone 2, trust 0, install 1, uv sync 1, bd bootstrap 4, check 256 pass; working tree snapshot: same stages, check 253 pass). Neither pass prints a reason, only "stage ...: pass Ns" lines.

Hook entry change (.config/pre-commit-config.yaml pre-push): `uv run --frozen --project backend python -m gate_runner pre-push --gate check -- just check` became `uv run --project backend python -m gate_runner pre-push --gate check -- uv run --project backend just check`. It LOST `--frozen` (the other hook, `blueprint gate hook`, line 59, keeps it). SessionStart workspace-init hook and read-only allowlist written to .claude/settings.json.

Remaining rows after step 3: layout.service-structure (owner), stack.hidden-files (owner), framework.vite.tests (owner, unproven-standard). Apply's own verification also listed failures not in the bare plan: gate.hooks-installed, backlog.sync-remote, layout.exceptions-confirmed (9 overrides decided_by not "owner"); bare counts these among the 3 fail / waiver rows differently.

### Defects
- D1 (hooks.entry-is-the-recipe fix): rewritten pre-push entry drops `--frozen` from the gate_runner `uv run`, so a pre-push can mutate backend/uv.lock; fix: keep `--frozen` in the template.
- D2 (verify): two ~255 s passes, 541 s of 636 s; neither says why two (clone vs working tree) nor why serial. Fix: print reason, run in parallel or skip the second when tree equals HEAD plus the plan's files.
- D3 (apply verification summary vs bare): apply reports 6 failing rows (gate.hooks-installed, backlog.sync-remote, layout.exceptions-confirmed, ...) that the following bare plan does not list as owner rows; bare says 3 fail. Fix: one row set for both.
- D4: apply exits 1 after a fully successful write because owner rows remain; ok by design but the final line should say "applied; 3 owner rows left".

Verdict: apply+gate green and idempotent; not compliant until 3 owner rows (and D1) are settled.
