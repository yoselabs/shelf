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

## Run 6 (2026-12-20)

Blueprint: shelf origin/main e6fe7791 (after PR 552). Fresh `git clone --no-hardlinks` of fda-docs-agent HEAD 3ba15e1 (pins blueprint-v0.43.10) into scratchpad `fda-run6`; real repo untouched; `mise trust` on the clone's `.config/mise.toml` (tool pins only, read first). No hand edits to the clone.

| step | result | wall |
|---|---|---|
| 1 bare, `--project packages/blueprint` (the brief's command) | WRONG PLAN: 4 legacy parts `blocked: ... legacy part, cannot tell an edit from an update`, digest 247ecde4502d, rc 1, 9101 B. Cause below (defect A1) | 8 s |
| 2 apply with that digest | rc 2, "nothing written", every file back | 7 s |
| 3 bare, `uv run blueprint` from the shelf root (the real entry) | plan correct: 4 `reconcile legacy part`, pins .43.10 to .43.13, 4 row fixes (hooks.entry-is-the-recipe, stack.hidden-files, agents.workspace-init-hook, agents.read-only-allowlist), 3 would-change parts + workspace-init; digest 2e6dc9fcaed5, rc 1, 16325 B (stdout), first run built 317 packages | 24 s |
| 4 apply --approve 2e6dc9fcaed5 | rc 1, last line `apply: applied, 3 rows left`; 9 files written + .config/pre-commit-config.yaml, .claude/settings.json, frontend/biome.jsonc, justfile, receipt | 236 s |
| 5 bare again | converged: "nothing to write"; State failing; 3 owner rows; 106 pass, 3 fail, 19 not run; digest bd665c4489bc; rc 1; 1013 B | 11 s |
| 6 apply --approve bd665c4489bc | "nothing to write ... nothing written", rc 1; git diff md5 identical before/after | 8 s |
| 7 `just check` (bare, bg) | RED rc 1: 15 ok, 1 skipped, 1 FAIL `frontend::lint` (biome: 16 errors, 4 warnings, 36 infos in the newly included dev/ and tests/); backend:test 523 s under load 21-58 | 771 s |

Apply stages (step 4): audit 15, plan 5, reconcile legacy parts 1, shelf pins 5, write files 7, row fixes 54, render with the pinned blueprint 2, verify 147. Verify ran ONE pass (D17 holds): working-tree snapshot only (mise trust 0, install 1, uv sync 1, bd bootstrap 4, check 127 s). Total 236 s vs 636 s in Run 5.

### Expectation test: the three owner rows from Run 5

| row | before (run 5) | now | verdict |
|---|---|---|---|
| layout.service-structure | 4 files | 3: `frontend/build_stamp.py`, `frontend/dev/dev-server.mjs`, `frontend/dev/shell-plugin.mjs` (the dotfile config no longer flagged: D1 false positive fixed) | remaining = (b) real gap, D1 option A: move to `frontend/scripts/` |
| stack.hidden-files | 9 findings | 1: `frontend/tests/fixtures` ("biome includes negation"); lock file, tool configs, `.dev` gone (D2c), `frontend`/`dev`/`tests` holes closed by the row fix (D2b) | remaining = (b) D2a: owner writes one allow line |
| framework.vite.tests | fails, waiver does not cover | still failing, unchanged; `unproven-standard`; the waivers `stack.node.tests` / `stack.node.coverage` are in effect but this row ignores them | (a) D3 NOT done |

Wording of the remaining rows (bare and `--audit`, identical): the owner line is the generic fixer text only, e.g. `stack.hidden-files: close the exclusion, or give it a one-line reason in .config/hidden-files/allow.toml`. It does NOT name the finding (`frontend/tests/fixtures`), does NOT print the ready allow line, does NOT list options. The findings appear only in apply's verification block (service-structure lists its 3 files; hidden-files finding is visible only through the python API `hidden_files.problems`). So none of the three is a human-friendly owner card. Defect A3.

### Defects (a = blueprint)
- **A1 (a) launcher env drops any-knowledge, error swallowed.** `uv run --project packages/blueprint blueprint` has no `any_knowledge` in its env (packages/blueprint/pyproject.toml does not depend on it; only the shelf root env has it). `reconcile.candidates` catches `ModuleNotFoundError` (template.py `require_templates`) and returns `{}`, so the 4 legacy parts show as `blocked` with the misleading "move custom recipes ... delete the part" advice, and apply (rc 2) dead-ends exactly like Run 1. The real message ("any-knowledge is missing from this environment; run uv sync --locked") is never shown. Fix: declare any-knowledge as a runtime dependency of packages/blueprint (it needs its templates), and never swallow it: a missing template package is a hard diagnosed error. Failing scenario: run blueprint from an environment without any_knowledge against a repo with a legacy part; expect stderr/State "blueprint cannot read its templates: ...", exit 3, never "blocked: legacy part".
- **A2 (a) D18 hole: an overridden `gate.clean-clone` hides a red gate.** `verification.red_gate` returns "" when `tally.fails_exit(row)` is false, and fda's agent-written override of `gate.clean-clone` makes it false. Result: the fresh-clone gate is red (frontend::lint, caused by the very biome include apply wrote) yet the last line says `apply: applied, 3 rows left` with no "fresh clone's gate is red". The verify line prints "saw: just check fails in a fresh clone (133s)" but the closing line and exit count ignore it. Fix: red_gate judges the clone's own result (failed vs over budget), not the exception state. Failing scenario: repo with an override of gate.clean-clone and a clone check that fails on a lint error; apply must end `applied, N rows left; the fresh clone's gate is red: <step>`.
- **A3 (a) owner rows state the generic fix, not the finding or the options.** Needed: row = finding list + the ready fix + options (D2a: `"frontend/tests/fixtures" = "recorded fixture data ..."`, D1: move list to frontend/scripts, D3: waive or port). The data exists (`hidden_files.problems`, service-structure evidence) but the plan prints only the `fix` string. Failing scenario: bare on a repo with one hidden-files finding; expect the plan line to contain the path and an allow line to paste.
- **A4 (a) D2b fix turns the repo's gate red, silently.** The `stack.hidden-files` row fix (biome `includes` + `dev/**`, `tests/**`) is correct per D2b, but fda's lint then reports 16 errors, 4 warnings in code never linted. apply writes it, reports `applied`, and (A2) hides the red gate. By D2b the agent fixes the findings afterwards, but nothing in apply's output says "agent work left: biome findings in dev/ tests/". Fix: the row fix's plan entry states the consequence ("N biome findings likely"), or apply runs the linter once and prints the count. Not a wrong fix, a missing follow-up row.
- **A5 (a) framework.vite.tests ignores the node waivers (D3 not done).** One missing test runner still fails two rows. Fix: the vite row reads `stack.node.tests` waiver (or evaluates under it). Failing scenario: repo with waiver on `stack.node.tests` and no vitest; vite row must report waived, not failing.
- **A6 (c/minor) D19 not demonstrable here.** `engine_fallback` is in the JSON and the State line text exists in status.py, but this run never hit a fallback (the pin predates the engine; State stayed `stale`/`failing`). Untested, not failed. Also: with no `--frozen` pinned engine reachable offline, no sign whether the pinned engine judged. A State line "judged by: pinned v0.43.10 | running engine" would make it visible in both cases.
- **A7 (minor) bare 1 output size.** 16325 B (stdout) with four full diffs; after apply 1013 B. Plan listing the 4 row-fix diffs inline is long for an agent; consider `--diff` opt-in. First bare also prints 317 `Building` lines on stderr (uv, first run).
- **A8 (minor) `--audit --concern stack.hidden-files`** printed "State: current ... 0 pass 0 fail" i.e. a filter that selects nothing looks like success; `--audit` itself takes ~4 min (clean-clone gate) and prints the same generic owner lines.
- Confusing for an agent: `apply` without `--approve` is a bare usage error (rc 2); two different cwd/entry commands give different plans (A1); the 6 verification failures vs 3 bare rows (Run 5 D3) is still true (gate.hooks-installed, backlog.sync-remote, layout.exceptions-confirmed are audit-only; the 12 exceptions are all `decided_by` agent until the owner confirms D7).

Exit codes seen (D18): bare 1 (rows fail), apply with rows left 1, nothing written 1 (rows left) or 2 (refused/usage). Last lines: `apply: applied, 3 rows left` (should add the red gate, A2), `apply: nothing written`.

Verdict: apply is fast (236 s), one verify pass, idempotent (step 6 zero change), converged plan. D1/D2b/D2c done (rows shrank 4 to 3 and 9 to 1); D3 not done; D18 leaks (A2); owner rows lack the finding text (A3). Remaining rows: service-structure (b), hidden-files (b, one allow line), vite.tests (a, A5).

## Dev servers (2026-12-20)

Read from the real fda-docs-agent (HEAD 3ba15e1), read-only.

- Start: `just dev [--no-open]` (root justfile) runs `python3 -B backend/tools/guard.py --max-rss-mb 4096 --timeout 0 -- uv run --frozen --project backend python -B backend/tools/dev.py`. No separate backend or frontend recipes; `just dev-reset` wipes `.dev/` except `config.toml`.
- `backend/tools/dev.py` (393 lines) starts the review server (python, `serve.py`) and Vite (HMR, `frontend/dev/dev-server.mjs`, `--host 127.0.0.1 --strictPort`), watches sources (a backend or data edit re-renders and the page reloads, a frontend edit goes through HMR), prints one URL, Ctrl-C stops all.
- Ports: none hard-coded (grep for 8000, 5173, 4173, 3000, 8080: no hits outside docs and tests). `Session.__init__` calls `free_port()` twice (`socket.bind(("127.0.0.1", 0))`, read the port, close): one for the Python server, one for Vite. Race: the port is released before the child binds it (a parallel session can take it in the gap); Vite's `--strictPort` then fails loudly, the Python server's behaviour on a taken port is not checked.
- Frontend to backend: `frontend/dev/dev-server.mjs` reads env `DEV_PY_PORT` and `DEV_DIR` (set by dev.py; the script throws without them) and proxies `/decisions /status /sync /settings` to `http://127.0.0.1:${DEV_PY_PORT}` rewriting Origin. So the frontend always gets the backend port of its own session; no cross-project connect through a fixed port. `frontend/vite.config.ts` is the production lib build only (no `server`, no proxy).
- Concurrency per worktree: `.dev/dev.json` (url, pid, vite_port, python_port, shipped_page) and `.dev/dev.pids` (pid role per child); a second `just dev` in the same worktree prints "already running ... url" and exits; a dead session's leftovers are cleaned by checking the pid still is a serve.py or vite process. `.dev/` is git-ignored, so each worktree has its own record; `dev.json` is the discovery point for an AI session (`--no-open`).
- Gaps for the next task: (1) pick-then-release port race (hold the socket until the child starts, or let the child bind port 0 and report it); (2) the port choice is not shared across worktrees (the OS picks free ports, so collisions are impossible except the race, but a human cannot tell which preview belongs to which worktree: no name in the URL or a registry); (3) restart of one side is not supported without restarting both (the session owns both ports for its life: a backend-only restart re-picks? check `restart` handling at dev.py ~L175-250 before designing); (4) all of this is fda's own `dev.py`, not generated or checked by blueprint: no row knows a dev server exists.
