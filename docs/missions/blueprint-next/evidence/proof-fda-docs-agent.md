# Proof run: blueprint on fda-docs-agent (scratch clones)

Source: shelf origin/main worktree (blueprint-v0.43.13 pins in plan). Clones: scratchpad/pf1 (main run), pf2 (injected failure). /Users/iorlas/Workspaces/fda-docs-agent untouched. Note: scratchpad/proof-fda was already non-empty, so fresh dirs pf1/pf2 were used.

| step | result | wall s |
|---|---|---|
| 0 | bare blueprint with cwd = clone: raw mise "config not trusted" error, no blueprint output (rc 1). Ran with cwd outside the clone after that | 1 |
| 1 bare | State: stale; stacks python-uv + node; exit 1; plan: write justfile parts, pins to v0.43.13, fix agents.workspace-init-hook, fix agents.read-only-allowlist, 4 blocked legacy parts, 3 would-change parts; owner 11, agent 3. Text output prints NO digest when blocked; only `--json` shows it (602f04967929) | 19 |
| 1b | `apply` refused: mise config untrusted -> I ran `mise trust --yes <pf1>` (documented fresh-clone step; config is only tool pins) | 1 |
| 2 apply | rc 2, nothing written (rolled back, "upgrade files restored"), git status 0 | 50 |
| 3 rerun bare | plan NOT empty: same 13 plan lines, State stale | 30 |
| 4 apply again | rc 2, 0 files changed (git status 0, diff 0) | 27 |
| 5 `just check` | red at 2nd recipe: `beads-lint: bd's database does not answer -- run bd bootstrap`; gate never reached real steps | 47 |
| 6 injected (unreachable default uv index in backend/pyproject.toml) | apply rc 2; only my injected edit differs; apply never reached `uv lock` (blocked earlier), so rollback-on-uv-lock-failure is UNPROVEN. Also the digest changed because of my edit (expected) | 24 |

## Failed rows / blockers
- gate.just-fmt, gate.one-command, hooks.entry-is-the-recipe (agent); 11 owner rows (node/vite unproven-standard, layout.service-structure, stack.hidden-files).
- Apply blocker: .config/blueprint/{base,python,shell}.just and step-inputs.toml "legacy part, cannot tell an edit from an update".

## Defects (blueprint, not fixed in the clone)
1. Legacy-part reconcile (render/upgrade): consumer's parts were rendered by an older blueprint (no checksum header), so every apply dead-ends. Fix: reconcile compares the file to the known historical renders (hash table of past releases); equal to any -> overwrite; else name the diff. Today the only way out is hand-deleting files, which the owner forbids.
2. Text `blueprint` output hides the digest when the plan has blocked rows; the next step (`apply --approve DIGEST`) cannot be taken from the text. Fix: always print `Digest:`; or print why apply cannot run.
3. Cwd = untrusted-mise clone makes `uv run ... blueprint --repo .` die with a raw mise error. Fix: bare blueprint documented/diagnosed (mise_trust.py exists) before any shim call.
4. Plan stays non-empty after a refused apply is correct, but "State: stale" gives no per-row apply-ability; fine once 1 is fixed.
5. Gate order: `beads-lint` fails before anything on a fresh clone; workspace-init hook (in the plan) would run `bd bootstrap`, but apply never lands it because of 1.

## Owner decisions
- mise trust of a clone (I did it for the scratch clones only).
- Whether fda-docs-agent's customized recipes (run-guard wrappers in blueprint.toml, 9 exceptions) move to its own justfile as the legacy message demands.
- 11 owner rows (node tooling proof, service layout).

## Re-run (2026-12-19, shelf origin/main fd601411, scratch clones proof2-a / proof2-b)

Engine: `uv run --offline --project shelf-main2/packages/blueprint blueprint --repo <clone>`; `apply` takes `--repo` after the verb.

| step | result | wall |
|---|---|---|
| 0 mise | run from inside the clone: raw `mise ERROR ... not trusted` from the uv shim (no blueprint text). Run from outside with `--repo`: blueprint prints the diagnosis + `mise trust --yes <clone>`. Ran it on both scratch clones. Owner decision on the real repo. | 1 s |
| 1 bare | State: stale; Plan rows + `Digest: a727ed843f51` + `Next: blueprint apply --approve ...` all in text. Read-only (git clean). | 37 s |
| 2 apply | wrote 11 files (parts, guards, frontend/node.just, workspace-init, pyproject, uv.lock, justfile, .claude/settings.json). 3 clean-clone `just check` runs inside (2 fail, 1 pass), verify=342 s, row fixes 664 s. | ~1080 s |
| 3 bare | Plan empty. agent: `gate.recipe-calls`, `hooks.entry-is-the-recipe`. owner: `layout.service-structure`, `stack.hidden-files`, `framework.vite.tests` (unproven-standard). 104 pass / 5 fail. | ~13 s |
| 4 apply again | "nothing to write", git status and diff hash identical, rc=1 (failing rows remain). | 13 s |
| 5 `just check` (a) | RED, 82 s. First failing step: `repo:blueprint` (all 15 others ok). Cause: render check, 3 differences (`base.just`, `step-inputs.toml`, `python.just`): apply rendered them with main's engine, but the gate runs the repo's pinned `blueprint-v0.43.13`, which renders differently. Blueprint defect (version skew). | 82 s |
| 6 uv lock fails (b) | rc=2, 61 s. Row: `shelf pins` (`upgrade: uv lock in backend`). `uv.lock`, `pyproject.toml`, `.claude/settings.json` unchanged, BUT the earlier `reconcile legacy parts` step had already deleted 4 legacy part files and edited `justfile` (dropped `import shell.just`); new parts never written. Half-applied, not rolled back. Blueprint defect. | 61 s |

Defects (blueprint, not the consumer):
- D1 `reconcile legacy parts` runs before `shelf pins` and is not rolled back when pins fail. Fix: run `uv lock` first (or stage every write, commit atomically / restore on failure).
- D2 apply renders parts with the running engine, then pins the repo to a tag whose render differs, so `repo:blueprint` goes red at once. Fix: pin the tag whose render equals the running engine (release first), or refuse to pin a tag the engine does not match, or render with the pinned engine.
- D3 `gate.recipe-calls` (`steps` uses `--label`, which "blueprint" lacks) and `hooks.entry-is-the-recipe` (hook runs `uv run blueprint` vs recipe `uv run --project backend --frozen blueprint gate hook`) stay as agent rows after apply; apply wrote the hook recipe but verification flagged them. Fix: apply should write these, or the recipe/check should agree.
- D4 Running bare from inside an untrusted-mise clone gives no blueprint diagnosis (the uv shim dies first); only `--repo` from outside does.
- D5 apply takes ~18 min (3 clean-clone checks). Fix: one verification, not one per row group.

Owner decisions (reported, not taken): `mise trust` on the real repo; `layout.service-structure`, `stack.hidden-files`, `framework.vite.tests` (vitest or keep the existing waiver).

## Run 3

Source: shelf origin/main 9c7ac49f (PRs 540, 541), launcher `skills/blueprint/trust-first`, engine via `uv run --project <shelf> blueprint --repo .`. Clones: proof3-a, proof3-b (scratch). Consumer pins blueprint-v0.43.13.

| step | result | wall |
|---|---|---|
| launcher in untrusted clone | printed the one-line diagnosis first, exit 3, nothing run (names the clone dir, not `.config/mise.toml`). `mise trust --yes` run on both scratch clones: OWNER DECISION | 0s |
| 1 bare | exit 1, digest 4c71aaa7c88d in text, git clean; 5 fail, 3 owner rows | 96s |
| 2 apply --approve | exit 1; wrote 12 files (git status below); verify=423s inside the pins stage; row fixes ran `just check` clone stages (265s ok, 110s fail, more) | 1379s |
| 3 bare again | NOT empty: 3 render diffs (base.just, python.just, step-inputs.toml) + `blocked: shelf pins ... NOT converged` + agent gate.recipe-calls, hooks.entry-is-the-recipe + owner layout.service-structure, stack.hidden-files, framework.vite.tests | 36s |
| 4 apply again | refused (exit 2): "uncommitted changes in files it would overwrite: base.just, python.just, step-inputs.toml"; zero files changed (status + diff identical) | 56s |
| 5 just check | gate steps all green (16 ok, 1 skipped, 138s); `check-extra` red: `frontend::tests` DOM snapshot drift (`data-starting-style` attr, a dependency bump), consumer's own code, not blueprint | ~302s |
| 6 proof3-b dead index | apply failed on `uv lock` (backend/uv.toml dead index); "every file is back as it was before apply"; full-tree sha + git status IDENTICAL | 65s |

Step 6 note: an env-var dead index (UV_INDEX_URL) breaks the launcher's own `uv run`, so the dead index was a `backend/uv.toml` in the clone only.

### Defects (blueprint)
1. Does not converge: apply renders with the PINNED engine (v0.43.13) while the audit judges with the running engine (main). The pinned render differs from main's (header `# rendered by ... sha256=`, `fix` recipe, typecheck scope), so the second plan lists base.just, python.just, step-inputs.toml again and the repo can never reach an empty plan until a tag newer than main is cut and pinned. Fix: the audit/plan must judge render with the same engine apply renders with (or apply must bump the pin to the engine's own tag before rendering), and the second plan must not list rows apply just wrote.
2. Step 2 is 1379s: verify=423s in the pins stage plus repeated `just check` clone stages in row fixes. Fix: verify once, not per row/stage.
3. After a failed apply (step 6) the log still prints "apply: reconciled legacy part ..." lines after "every file is back"; misleading. Fix: print them only on success.
4. Launcher diagnosis names the repo dir, not the config file, in `mise trust --yes <path>`.

### Owner decisions
- `mise trust` of the consumer's mise config (done on scratch clones only).
- Open: layout.service-structure, stack.hidden-files, framework.vite.tests (vitest).
- fda consumer: frontend DOM snapshot drift (data-starting-style) needs a snapshot update.

## Run 4

Source: shelf origin/main f7f079145271318fb379eb3f3a3acc9457b0b2a9 (PRs 540-542), launcher `skills/blueprint/trust-first`, engine `uv run --project <shelf> blueprint --repo .`. Clones: proof4-a, proof4-b (scratch, fda HEAD 3ba15e1). Pins blueprint-v0.43.13.

| step | result | wall |
|---|---|---|
| launcher, untrusted clone | printed the one-line diagnosis first, exit 3, ran nothing, NAMING `.config/mise.toml` in full: YES (fixed since run 3). `mise trust --yes <clone>/.config/mise.toml` run on both scratch clones: OWNER DECISION | 0s |
| 1 bare | rc=1, digest f472035da24a in text, git clean. audit 33s, plan 10s | 44s |
| 2 apply --approve | rc=1 (5 rows remain), 11 files modified/deleted + 1 new (`workspace-init`): .claude/settings.json, base/guards/node/python .just, modules/frontend.just, shell.just (deleted), step-inputs.toml, backend/pyproject.toml, backend/uv.lock, justfile. Stages: audit 40, plan 12, reconcile legacy 10, shelf pins 11, write 9, row fixes 7, render with pinned engine 1, verify 544 | 636s |
| 3 bare again | CONVERGED: no render rows. Plan = agent `gate.recipe-calls`, `hooks.entry-is-the-recipe`; owner `layout.service-structure`, `stack.hidden-files`, `framework.vite.tests` (unproven-standard). 104 pass / 5 fail. Digest bd665c4489bc | 10s |
| 4 apply again | "nothing to write", rc=1; git status, git diff hash and full-tree hash (excluding .git) identical | 10s |
| 5 `just check` | GREEN rc=0: 16 ok, 1 skipped (lint-changed: no file changed), then check-extra incl. "14 DOM snapshots match", style ledger, screenshot matrix. backend:test 89s (over 60s budget). The run-3 frontend snapshot drift did NOT recur | 241s |
| 6 proof4-b dead index (backend/uv.toml) | apply failed at `shelf pins` (uv lock rc=2), "every file is back as it was before apply"; git status and full-tree hash IDENTICAL; "reconciled legacy part" lines no longer printed after the failure | 64s |

### Defects (blueprint)
1. Verify not once: `verify` ran the clean-clone `just check` TWICE (260s + 252s of 544s), step 2 = 636s. Fix: the second clone pass is redundant (apply writes, verify the result once); find the second caller in apply's verify stage and drop it or share the receipt.
2. `gate.recipe-calls` and `hooks.entry-is-the-recipe` still agent rows after apply (same as run 2/3): the gate's `steps` recipe and the hook entry disagree with what the checks want, so apply never converges these two. Fix: apply writes the hook entry as `uv run blueprint gate hook` (pinned engine) and the check accepts the rendered recipe forms.

### Owner decisions
- `mise trust` on `.config/mise.toml` (done on scratch clones only).
- layout.service-structure, stack.hidden-files, framework.vite.tests (vitest vs waiver).
- Frontend snapshot drift gone in this run: no consumer action pending.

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
