# Blueprint onboarding of fda-docs-agent: full feedback

For: the blueprint maintainer (Denis). Written 2026-12-15 after the onboarding session (branch `blueprint-adopt`, 157 commits on the branch, 93 since master tip `f3e558b`).
Engine used: unreleased shelf `911f55cab` (blueprint 0.43.10 metadata), run from `bpnext-gc` via `PYTHONPATH`, later as a locked dev dependency (`blueprint-v0.43.10` git tag). Shelf main (`d2116c80`) was read for "by design or missing" judgements; it was not run.

Conventions in this file:
- "Inference" marks a claim I could not prove from a log, a commit or the source.
- Severity: **blocks** (no honest green without a workaround), **wastes time** (workaround found, cost measurable), **cosmetic**.
- Sources: bead `fda-56m` (22 items), bead `fda-l9p`, the handover, `git log` of `.config/*`, `backend/pyproject.toml`, `justfile`, `docs/decisions.md`, the session transcript (`962ec74d-...jsonl`), the engine and skill source in the shelf.
- Times are local (UTC+3), from commit timestamps; "transcript" line refs are not given because the file is 11 MB, the quoted text is.

---

## 1. Summary

### 1.1 Numbers

| Measure | Value | Source |
|---|---|---|
| Audit at start (12:09, no declaration) | pass 11, fail 12, warn 3, locked 8; 22 rows "-" (nothing to judge); `stacks: none detected` | transcript, first `check --audit` |
| After declaring the node stack (12:10) | rules switched on, but judged `./package.json`; totals not comparable | transcript |
| Mid run (12:23, full `--audit`) | pass 49, fail 21, warn 25, locked 6 | transcript |
| Before backend restructure (17:50) | pass 105, fail 1, warn 1, locked 6 | backend agent report |
| After backend restructure (17:54) | pass 104, fail 0 real, warn 3, locked 6; the one fail (`stack.tools-installed`) fixed by `c59efb1`, not re-audited then | backend agent report |
| Audit now (19:45 run, check set `3bda77f93519`) | pass 105, fail 0, warn 3, locked 6. Warns: `gate.clean-clone` (468 s vs budget 120 s, load average 19.4), `stack.pytest-temp-base` (machine state), `stack.hidden-files` (`../frontend` ruff exclude and `frontend/pnpm-lock.yaml` biome negation, no `.config/hidden-files/allow.toml`). Plus the notice "waiver `tools.uv-only` is unused". Stacks now detected: python-uv (backend/) and node (frontend/). All 6 locked rows are `framework.vite.*` | `uv run --frozen --project backend blueprint check --repo . --audit` |
| Waivers ever written | 7 (`stack.tool-pins`, `stack.mise-no-ranges`, `stack.python-uv.architecture`, `layout.stacks-in-own-folders`, `stack.node.tests`, `stack.node.coverage`, `tools.uv-only`); 7 live at once between 13:15 and 13:40 | `git log -p -G'blueprint.waivers'` |
| Waivers now | 3 (`stack.node.tests`, `stack.node.coverage`, `tools.uv-only`), all `until = 2027-01-31`, all in `backend/pyproject.toml` | `backend/pyproject.toml` |
| Overrides now | 2 (`gate.recipe-shadowing` scope `frontend::build`; `detection` scope `backend/tests`), both `decided_by = "agent"`, `expires = 2027-01-31` | `.config/blueprint.toml` |
| Edge | 1 (`node` to `python-uv` via `backend/ui/BUILD`) | `.config/blueprint.toml` |
| Gap items in this file | 22 from the bead + 20 new = 42 | section 3 |
| Pushes through the pre-push gate | about 16 (push.txt to push16.txt) | transcript |
| `just check` wall time | 119 s at 12:24 (clean clone); about 8 min at 15:27 to 15:35 after the Python standard; 597 s in the audit's clean clone at load average 15 | transcript, backend agent |

### 1.2 Time per phase (derived from commit and transcript times)

| Phase | Local time | What | Blueprint's part |
|---|---|---|---|
| 0. First audit | 12:08 to 12:12 | audit, declare node stack, mise pins | Told me almost nothing about the UI (blind spot), then the node rules judged the wrong folder |
| 1. Gate and hygiene | 12:14 to 12:27 | pnpm, hand-written justfile, AGENTS.md, beads, prek, bd strict config, UI moved to `frontend/` | Rows were precise here; `init` output unusable (item 4), justfile hand-written then replaced |
| 2. Node standard | 12:33 to 12:46 | biome, knip, depcruise, typos, audit, `[[module]]` | Good rows; two rows conflicted (item 11) |
| 3. Python standard | 12:54 to 13:15 | tooling pyproject, ruff/pyrefly preset, 7 parallel workers on 31 modules, waivers | Biggest cost: 1142 ruff findings (847 after per-file ignores), 837 pyrefly errors, 3 files over the 400-line cap |
| 4. Moves | 13:29 to 13:40 | Python to `backend/`, `sdsdrift` package, import-linter | Driven by `stack.python-uv.architecture` and by the owner's question, not by a layout row |
| 5. Release layout | 13:43 to 16:57 | uv release project, config.toml, doctor, workspace folder | No blueprint involvement: it has no concept of "release" |
| 6. Skill router | 17:08 to 17:17 | SKILL.md split | No blueprint involvement |
| 7. Restructure | 17:27 to 18:21 | frontend feature folders, backend `src/` layout, tests merged, zip loses `build_zip.py` and `tests/`, `just` pin | Triggered by the owner reading the tree, because **no row had objected to any of it** |

Wall clock from first audit to last blueprint commit: about 6 h 15 min. About 1 h 30 min of that reached a green gate; about 1 h of it was undoing structure blueprint had let through.

### 1.3 Verdict (5 lines)

1. The engine is strong at "is the tool configured": hooks, pins, pnpm-only, lockfiles, gitleaks, beads, receipts. Those rows were accurate and fixes were quick.
2. It is silent on structure: no row judged `src/` layout, test location, folder size, feature folders, or what the release ships. The repo went green with `build_zip.py` and unused tests in the BA's zip, a 678-line `App.tsx` and 25 flat files, and tests living inside the scripts folder.
3. Detection is the weakest link: the UI was invisible at depth 4, then judged at the wrong folder, and Python was detected at the root while the real code sat in `backend/`. "Green" meant nothing until the stacks were declared by hand.
4. Three exemption mechanisms in three files, a Python-only gate renderer, and a CLI that crashes on the documented no-install path cost real time and taught the agent to route around blueprint (raw tool commands, hand-written justfile, own waivers).
5. Net: worth it for a repo that already has the shape; poor guide for a repo that does not. The standard says where config lives, not where code lives.

---

## 2. Chronology

### 2.1 First audit (12:09)

- Command: `PYTHONPATH=<bpnext-gc>/packages/blueprint/src python3 -m blueprint check --repo . --audit`.
- Result: `stacks: none detected`; every stack row "nothing to judge". The `stack.detected` row's remediation said "add the stack's detection to blueprint/profile.py in the shelf", i.e. edit blueprint, which the skill forbids ("Never change blueprint from the consumer").
- The handover had warned about the blind spot (nbmm.65), which is the only reason the green-looking output was not trusted.
- Helped: the handover's expected-findings list. Hurt: the output itself.

### 2.2 Declaring the stack (12:10) and the wrong folder

- `[profile] stacks = ["node"]` in `.config/blueprint.toml` (`3e9e35d`). Node rules switched on and `tools.pnpm-only` caught `package-lock.json`.
- But `stack.node.*` judged `./package.json`, `./biome.json`, `./pnpm-lock.yaml` at the repo root, not the UI folder. Those rows could not go green no matter what the repo fixed. The only way out was to move the UI to `frontend/` (`4ea9bdf`, 12:27) and then declare `[[module]] path = "frontend" stack = "node"` (`bc28060`, 12:46), after which "detection now finds it".
- The move was done to satisfy the engine's detection depth, not for a product reason. It happened to match the owner's layout wish.

### 2.3 Waivers, and where they live

- Waivers were written as `[[tool.blueprint.waivers]]` in the pyproject, overrides in `.config/blueprint.toml`. Timeline:

| Commit | Time | Added | Reason in the file |
|---|---|---|---|
| `961d138` | 12:54 | `stack.tool-pins`, `stack.mise-no-ranges` | pandoc 3.14 has no patch part; `3.14.0` is a 404 on `mise lock` |
| `86052f0` | 13:12 | `stack.python-uv.architecture`, `layout.stacks-in-own-folders` | flat scripts folder run in place; skill must stay under `skill/` |
| `052abe9` | 13:15 | `stack.node.tests`, `stack.node.coverage`, `tools.uv-only` | `*_checks.mjs` suites are the tests, no vitest; engine reads git-ignored client workspace |
| `4573e4f` | 12:56 | override `gate.recipe-shadowing` (`frontend::build`) | committed bundle is built to a temp folder and diffed |
| `30cc49b` | 13:29 | override `detection` (`backend/tests`) | `.sh` check scripts would switch on the whole shell standard |
| `2f22268` | 13:40 | removed `stack.python-uv.architecture` | import-linter contracts added |
| `3912f8f` | 14:19 | removed `stack.tool-pins`, `stack.mise-no-ranges` | pandoc left mise for the locked `pypandoc_binary` |
| `4f5197f` + `5783449` | 17:50 | removed `layout.stacks-in-own-folders` | real `backend/pyproject.toml`, `[[module]] backend` |

- Two of the seven waivers disappeared only because the repo changed its design (pandoc to a wheel, flat scripts to a package), not because blueprint was fixed. The pandoc one is a real engine defect that was dodged, not resolved.
- Every waiver has `until = 2027-01-31`, the same date, written by the agent (the skill says "Never suggest a waiver yourself"; the handover told the agent to write them). None was put to the owner as a decision except `layout.stacks-in-own-folders`, which the agent waived on its own call (see 5).

### 2.4 Python standard (12:54 to 13:40)

- The root `pyproject.toml` was added only after the owner said "yes" to "do you want me to add the Python tooling so the last rows can go green" (rows `gate.runs-blueprint`, `gate.module-declared`, `stack.node.dep-audit` need blueprint and gate-runner from shelf git tags, i.e. a Python env).
- The agent then reverted it ("pulled blueprint's whole Python standard onto the skill's stdlib scripts and broke just typecheck and just test"); the owner said "we need python standard, why not?". Baselines on the stdlib scripts: ruff 1142 findings (847 with per-file ignores), pyrefly strict 837 errors, `apply.py` 799 lines, `render.py` 733, `store.py` 445 against a 400 cap.
- 7 parallel subagents fixed it in about 10 minutes of wall time (merged 13:03 to 13:06). That worked only because the agent could parallelise; there is no blueprint mechanism for a ramp (item 29).
- A duplicate session started from a UI card did the same work; the owner cancelled it. Not a blueprint issue.

### 2.5 Backend and frontend moves (13:29 onward, then 17:27 to 18:21)

- 13:29: Python moved from `skill/sds-drift-review/scripts` to `backend/` "zip layout unchanged" (`30cc49b`), with tests still at `skill/.../tests` then `backend/tests`, a root `tests/` for the new pytest wrappers, and a root `pyproject.toml`. Python code lived in three places for 4 hours.
- 13:40: `sdsdrift/` package (31 flat modules to 9 entry scripts plus a package) because `stack.python-uv.architecture` needs packages for import-linter.
- 14:13: the owner read the tree and asked why `backend/` was not a real project. The agent's answer table (transcript 14:16) is the best summary of the gap: "Blueprint's layout rows only check where tool config and rendered parts live. Nothing judges `src/`, test placement, a flat 25-file folder, feature folders or what the release holds."
- 17:27 to 17:54: frontend feature folders (`0431fec`, `09035de`, `1c8f256`), checks to `frontend/tests/`, `golden` renamed; backend as its own uv project with `src/` layout (`4f5197f`), `build_zip.py` and `tests/` removed from the zip (`f214188`), `[[module]] backend` (`5783449`), `backend/mod.just` (`dda7d60`), `just` pin (`c59efb1`, 18:21).

### 2.6 What helped, what hurt

| Helped | Hurt |
|---|---|
| Rows with a one-line fix: `secrets.scanner`, `hooks.*`, `tools.pnpm-only`, `stack.node.toolchain`, `backlog.*` | Detection depth and declared-stack judging the wrong folder |
| `gate render` giving a working `check` with receipts | `init` rendered a gate that needs a Python env in a node repo (item 4) |
| The `--audit` table with "first to fix" | No guidance where code should live; the table stayed green over structural rot |
| `[[module]]` plus `mod.just` once understood | `[[module]]` only node or python; `build` key undocumented (items 23, 26) |
| Clean-clone row catching a real failure (`render_check` failed on a fresh clone because a git-ignored demo fixture was missing) | Machine-state rows in a repo audit (items 16, 37) |

---

## 3. THE GAP LIST

Items 1 to 22 are the bead `fda-56m` list, in its order, each now with evidence and a fix. Items 23 to 42 were not logged (found in waivers, workarounds, history, the source, and while writing this).

### 1. `stack.detected`: detection depth, UI at depth 4 blind (nbmm.65)
- Did: printed `stacks: none detected` and "nothing to judge" for 22 rows; no node rule ran. Engine: `profile.py` `walk(repo, manifest, 3 if stack == "node" else 2, skip)` for the manifest search. The UI was `skill/sds-drift-review/ui/package.json`.
- Expected: either find the manifest or say "package.json exists at depth N beyond the search limit".
- Workaround: declare the stack (`3e9e35d`), then move UI to `frontend/` (`4ea9bdf`), then `[[module]]` (`bc28060`).
- Severity: **blocks** (silent green; the handover had to warn about it).
- Fix: detect from `git ls-files` (any depth, respects ignore); when a known manifest is tracked but beyond the limit, print it as a failing row, never "none detected". The remediation text must not tell a consumer to edit shelf code.

### 2. `stack.node.*`: judged `./`, not the module folder
- Did: with `[profile] stacks = ["node"]`, rows said `missing ./package.json with '"engines"'`, `./biome.json`, `./pnpm-lock.yaml` (audit 12:24). Only `tools.pnpm-only` saw the UI.
- Expected: judge the folder the manifest lives in, or reject a bare `stacks` declaration for a repo that has code in a subfolder and point at `[[module]]`.
- Workaround: move to `frontend/` and `[[module]]` (see item 1). Cost: roughly 25 minutes of rows that could never pass.
- Severity: **wastes time**.
- Fix: `[profile] stacks` resolves each stack to its first manifest's folder (the engine already stores `stack_roots`); or print "declared stack has no manifest at the root: use [[module]]".

### 3. `plan` verb crashes under `PYTHONPATH` (`PackageNotFoundError: blueprint`)
- Did: `plan --repo . --audit` run exactly as skill section 1 and the handover prescribe (`PYTHONPATH=<engine>/packages/blueprint/src python3 -m blueprint ...`) died in `plan.py:65` to `shelf_sources.snapshot_tag()` to `metadata.version("blueprint")`. Python was 3.15.
- Expected: `plan` works from a source checkout; skill section 2 step 3 says "`plan --repo . --audit` is the plan".
- Workaround: none; the agent built its own plan table from the audit rows. `init` did work on the same path.
- Severity: **wastes time**. The "no install" path is the one the skill documents first.
- Fix: fall back to the version in the source tree's `pyproject.toml` when package metadata is absent; add a test that runs every verb with `PYTHONPATH` and no installed distribution.

### 4. `init --no-hooks` renders a Python-only gate
- Did: in a node-only repo `blueprint init --repo . --no-hooks` wrote `.config/blueprint/base.just`, `step-inputs.toml` and a justfile headed "pinned as the `rust-just` dev dependency: `uv run just check`". The first `just check` failed: `No module named gate_runner` (`gate-start` runs `uv run python -m gate_runner`). The `init` summary said "audit: 21 of 73 checkpoints not passing" and listed the skipped hooks and the node `unproven-standard` rows as left; it said nothing about the Python prerequisite.
- Expected: a gate that runs in the repo's own stack, or an upfront "this gate needs a Python project with shelf git sources".
- Workaround: hand-written justfile (`7c34c13`, 12:16) with every check; replaced by rendered parts at 12:54 (`961d138`) once the Python env existed. About 40 minutes of the hand-written gate was thrown away.
- Severity: **blocks** for node-only repos.
- Fix: ship `gate-runner` as a pinned mise tool (like `bd`), or render a node-only gate that does not need Python; at minimum make `init` print "needs: pyproject.toml with blueprint and gate-runner from shelf tag" before writing.

### 5. `stack.tool-pins` and `stack.mise-no-ranges` reject pandoc `3.14`
- Did: `pandoc = "3.14"` rejected (needs x.y.z); `pandoc = "3.14.0"` made `mise lock` return 404 (pandoc's release is 3.14).
- Expected: the exactness rule accepts a version the registry actually resolves.
- Workaround: waivers `stack.tool-pins` and `stack.mise-no-ranges` (`961d138`, until 2027-01-31, reason "Blueprint defect, reported"). Removed in `3912f8f` when pandoc moved to the locked wheel `pypandoc_binary`; decisions.md records "consequence: pandoc is now 3.9.0.2, not the 3.14 mise pinned".
- Severity: **wastes time** here; would **block** a repo that needs a 2-component tool.
- Shelf main shows the fix in 0.43.6 covers only `pipx:` and `uv:` pins ("Other ecosystems keep their existing three-component rule", CHANGELOG 0.43.6). So pandoc-like tools are still rejected (inference from the CHANGELOG; not run).
- Fix: replace the regex with "pin is a single exact version, no range operators, and `mise lock` can resolve it"; or a per-tool allow in the profile.

### 6. `framework.vite.surface-integrity` demands the `--emptyOutDir` literal
- Did: the repo's gate builds into a temp folder and diffs against the committed bundle. The row wanted the literal flag.
- Expected: judge that the committed build is rebuilt and diffed, not the spelling.
- Workaround: `frontend/mod.just` runs `vite build --outDir "$tmp" --emptyOutDir` (the flag is pointless on a fresh `mktemp -d`; it is there for the row).
- Severity: **cosmetic**, but a sign of string-matching rows.
- Fix: see item 23; use `[[module]] build` and judge from the rendered `build-check`.

### 7. SKILL.md names both `docs/blueprint/blueprint.toml` and `.config/blueprint.toml`
- Did: skill lines 33, 49, 90 say `docs/blueprint/blueprint.toml` (classified/rejected, overrides, declared stack); line 53 and section 6 say `.config/blueprint.toml`. Engine reads `.config/` first, then `docs/blueprint/`, then root (`layout/blueprint_toml.py`: only a root file fails `layout.blueprint-toml-in-config`).
- Workaround: everything went into `.config/blueprint.toml`. `docs/blueprint/` did not exist in this repo until this file.
- Severity: **cosmetic**.
- Fix: one path in the skill (`.config/blueprint.toml`), `docs/blueprint/` only for `survey.md` and the report.

### 8. `gate.clean-clone` fails until a budget is recorded
- Did: `fresh-clone gate passed in 129s; no budget recorded; ... record clean-clone-seconds = 258` (fixed_by auto). A passing gate was a failing row.
- Expected: first green run records the baseline; the row fails only on regression.
- Workaround: `[settings] clean-clone-seconds = 258` (`dcd4c2c`), later `120` (`bc28060`, after a measured 119 s). The gate then grew (Python standard, pytest, coverage) to about 8 min; the budget was never raised. Audits since: 597 s at load average 15 (backend agent), 468 s at load average 19.4 (19:45); both warn against the 120 s budget. Also needs `MISE_TRUSTED_CONFIG_PATHS` when the repo is a worktree (row remediation text).
- Severity: **wastes time**; a stale budget makes the warn permanent.
- Fix: record on first pass; compare as a ratio to the last recorded run; ignore wall time when load average is high (see item 37).

### 9. `gate.hooks-installed` judges shared git config in a linked worktree
- Did: `core.hooksPath is hooks: a fresh clone runs no hooks, and prek refuses to install` (the repo's own old `hooks/` folder). The auto remediation `git config --unset core.hooksPath` hit the shared config; the value was also in `config.worktree` of the worktree.
- Workaround: unset in both places, then `prek install -c .config/pre-commit-config.yaml`. `hooks/pre-commit` renamed to `hooks/ui-bundle` (`8615141`).
- Severity: **wastes time**; risk: unsetting shared config changes every other worktree.
- Fix: the row prints which scope holds the value (`--show-scope`) and the remediation targets that scope; warn when a linked worktree is judged.

### 10. `bd init` writes into the main checkout from a worktree and auto-commits editor files
- Did: the skill's gotcha command `bd init --skip-hooks` (commit `fe7f116`) created `.beads` and `.beads.gate.lock` in the main checkout and auto-committed `.agents`, `.claude`, `.codex`, `.cursor`, `CLAUDE.md` there. The handover said "never touch the main checkouts of other repos"; this was the repo's own main, still against the grain.
- Later: `backlog.worktree-database` failed (`.beads/embeddeddolt exists in this worktree: bd has a private database here`); the worktree DB was removed and `BEADS_DIR` pointed at main.
- Workaround: deleted the two untracked paths in main, reset the auto-commit, removed editor files, re-init with `BEADS_DIR`. A later `git add -A` also committed things not intended.
- Severity: **wastes time**, and a trap (writes outside the worktree).
- Fix: skill and `blueprint init --beads` detect a linked worktree and set `BEADS_DIR` to the main checkout's `.beads` before `bd init`; add `--no-editor-integration` (or the bd equivalent) to the documented command.

### 11. `layout.root-files-in-config` wants typos in `.config/`; `stack.node.spelling` wants it at the root
- Did: audit 12:45: `layout.root-files-in-config: typos.toml at the root`; the spelling row looked for the root file.
- Workaround: `.config/typos.toml`, the hook and recipe pass `--config .config/typos.toml` (`bc28060`).
- Severity: **wastes time** (two rows could not both pass without the flag).
- Fix: the spelling row accepts `.config/typos.toml` when the gate passes `--config`; render that flag.

### 12. `[[override]]` takes `expires` as a TOML date; nothing documents it
- Did: `expires = "2027-01-31"` (string) produced `override 'gate.recipe-shadowing' (frontend::build) needs an expires date, or an adr citing the decision record`, though it had one.
- Workaround: unquoted `expires = 2027-01-31` (`4573e4f`, transcript 09:56).
- Severity: **cosmetic**, but the message is wrong.
- Fix: say "expires must be an unquoted TOML date" or accept an ISO string.

### 13. `blueprint.node_audit` and the module/gate rows need the Python env
- Did: `stack.node.dep-audit` runs `python -I -m blueprint.node_audit`; `gate.runs-blueprint`, `gate.module-declared`, `gate.guards-have-red-tests` need blueprint and gate-runner from `https://github.com/yoselabs/shelf` tags. A node-only repo cannot go green without a Python project.
- Workaround: the root `pyproject.toml` (12:54; decisions.md first said "Python tooling is not added yet; three rows stay red"). For a release that is stdlib/uv only this meant a second Python project with a dev group only used by the gate.
- Severity: **blocks** (by design per ADR 0023, I think; inference) but undocumented as a prerequisite.
- Fix: say so in `init` and the skill (item 4); or ship the audit as a standalone script.

### 14. Tracked generated file `demo/edge/sds-review-react.html` shows the build is not reproducible there
- Did: no row notices a tracked file that a fresh build changes. The agent found it by hand: it is tracked, generated, stale against a fresh render; tests pass on the committed copy. Left in place (`git checkout` to restore).
- Expected: a row "tracked generated files equal a rebuild" beyond the declared `build` folder.
- Severity: **cosmetic**; the same shape as the committed bundle, which the vite rows do cover.
- Fix: generalise `build-check` to a list of declared generated paths (`[[module]] build = [...]`) or a `gate.generated-files` row.

### 15. No vertical-slicing guidance or row
- Did: bead `fda-l9p`. The owner expected the standard to prescribe one folder per feature; searched `vertical slice`, `by-feature`, `feature folders` in engine and skill: no match.
- Workaround: done by hand on 2026-12-15: frontend feature folders with dependency-cruiser rules (`feature-through-entry`, `shared-is-a-leaf`, `app-through-entry`, unknown-folder refusal; decisions.md). Backend by command family with import-linter layers.
- Severity: **wastes time** (owner caught it, not blueprint).
- Fix: see section 4.5 and top-10 item 3.

### 16. `tools.uv-only` reads git-ignored files; fails in the main checkout only
- Did: `walk(ctx.repo, file, 3, ctx.profile.ignore)` in `concerns/tools/banned.py` walks the filesystem, not git. It found `poc/sim/sds-review-workspace-CONFIDENTIAL/requirements.txt`, a git-ignored client workspace. A worktree has no such folder, so the row passed there and the waiver was reported "unused: delete it".
- Workaround: waiver `tools.uv-only` in `backend/pyproject.toml` (`052abe9`, until 2027-01-31). Kept, because deleting it breaks the main checkout (backend agent: "still flagged unused; I left it").
- Severity: **wastes time**; a waiver that is both necessary and "unused".
- Fix: walk `git ls-files` plus untracked-not-ignored. Until then the supported answer is probably `[[override]] id = "detection" scope = "poc"` (the repo already uses it for `backend/tests`; inference, not tried).

### 17. `layout.stacks-in-own-folders` demands pyproject, `uv.lock`, `tests/`, `demo/` move into the Python folder; `[[module]]` does not change it
- Did: with a root tooling pyproject, Python is a code base at the root; the row wants it in `backend/` plus the root-level `tests/` and `demo/`. Declaring `[[module]] backend` did nothing for the row (backend agent, 13:29 to 14:15).
- Workaround: waiver (`86052f0`, text: "the owner's layout is the three folders... Blueprint does not accept a [[module]] path override for it"); removed when `backend/pyproject.toml` became real (`4f5197f`).
- Severity: **wastes time**; the real cause was the root pyproject, which the row did not say.
- Notes: by design under ADR 0034 (backend/ and frontend/ names), but the remediation lists files rather than the cause. In another repo (ogy) the same row is waived with "it wants python-uv under backend/ ... the move rewrites every path ... its own change" (transcript 09:51, ogy pyproject waivers dated 2026-12-04): the row is being waived by consumers as a habit (inference).
- Fix: remediation: "pyproject.toml belongs in the Python folder; move it and declare `[[module]]`"; accept a declared module as the code base's home.

### 18. A module three folders deep (`backend/tests`) switches on the whole shell standard
- Did: `.sh` check scripts (`smoke.sh`, `export_test.sh`, `sync_test.sh`) at `backend/tests/` are the backend's own checks run under pytest; at depth 3 shell detection (`walk(repo, "*.sh", 3, ...)` in `profile.py`) switches on shfmt, shellcheck, bats.
- Workaround: `[[override]] id = "detection" scope = "backend/tests"` (`30cc49b`, reworded `5783449`, until 2027-01-31, `decided_by = "agent"`). `just scripts` runs shellcheck on them anyway.
- Severity: **wastes time**.
- Fix: size-gate the shell standard (a few test scripts are not a shell project); or let `[[module]]` carry `shell = false`.

### 19. No session-start guidance to verify with the repo's `just` recipes
- Did: shipped session hooks are `bd prime` and the stop check (shelf `docs/research/blueprint-skill/design.md:164`: "ship the two existing ones only"). An agent put raw `uv run ruff check . --fix`, `uv run pyrefly check`, `uv run lint-imports --cache-dir ...` in worker briefs. Raw calls skip gate receipts, flags drift from the gate, and can pass while `just check` fails.
- Owner asked "isn't blueprint has preload commands in session which does it all better?" Answer: no.
- Workaround: `AGENTS.md` line 20 ("Verify with `just` recipes ... `just check` last").
- Severity: **wastes time** (and trust).
- Fix: render an AGENTS.md block plus a SessionStart hook that prints `just --list` groups; add a row `agents.verify-with-just`. See section 5.

### 20. No row judges structure
- Did: nothing for `src/` layout, tests location (tests ended up inside the scripts folder), a flat folder of 25 files, feature folders, or Python in `backend/` with pyproject at the root. `layout.*` rows check only tool config and rendered parts.
- Severity: **wastes time**; see section 4.
- Fix: see section 4.

### 21. `[[module]]` detection: Python auto-detected at root because pyproject is there
- Did: the real Python folder `backend/` was never a module; declaring it did not satisfy `layout.stacks-in-own-folders` (item 17). `[[module]] stack = "python"` while the edge uses `"python-uv"` (item 26).
- Severity: **wastes time**.
- Fix: when a declared module's folder holds source files and no manifest, warn "module has no manifest; manifest is at ./pyproject.toml".

### 22. No release-content row
- Did: `build_zip.py` and the whole `tests/` folder shipped in the BA's zip with every gate green; found by the owner reading the tree on 14:13, fixed in `f214188` (decisions.md: "The zip no longer ships `tests/` or `build_zip.py`").
- Severity: **wastes time** (and exposes maintainer tooling to a client).
- Fix: section 4.4.

### 23. `[[module]] build = "<folder>"` is the supported way to gate a committed build; nothing points at it (new)
- Did: shelf CHANGELOG (the "Vite recipes are rendered" entry) and `module_decl.py` define `build` on a node module: the gate renders `build-check` that rebuilds with `vite build --outDir <temp> --emptyOutDir`, diffs, and fails naming `just ui::build`. The repo did exactly that by hand: `frontend/mod.just` overrides `build`, `frontend/build_stamp.py --verify`, plus `[[override]] gate.recipe-shadowing` scope `frontend::build`. Neither the skill nor `check --list` mentions `build`. (Inference: `build = "backend/ui"` would have removed the override and items 6 and 12.)
- Severity: **wastes time**; also the `gate.recipe-shadowing` override exists today.
- Fix: mention `build` in the skill's Gotchas and in the `framework.vite.*` row remediation ("a committed build folder: declare it on the module").

### 24. Three exemption mechanisms in three files (new)
- Did: `[[tool.blueprint.waivers]]` (id, reason, since, until) in a pyproject; `[[override]]` (id, scope, reason, decided_by, expires or adr) in `.config/blueprint.toml`; `[[profile.classified]]`/`[[profile.rejected]]` for facts; plus `.config/hidden-files/allow.toml`, `.config/gate-inputs.toml`, `[[profile.ignore]]` (legacy, still read). Waivers for node rows (`stack.node.tests`, `stack.node.coverage`) sit in `backend/pyproject.toml`, a Python file; a node-only repo has no home for them. After the move, waivers moved with `pyproject.toml` (`4f5197f`).
- Severity: **wastes time**.
- Fix: one exemption table (`[[override]]`) in `.config/blueprint.toml`; waivers become an alias; the skill states the single place.

### 25. `just` pin: mise or `rust-just` dev dependency (new)
- Did: the rendered `base.just` header says "pinned as the `rust-just` dev dependency: `uv run just check`". Rows wanted `just` in mise for the node stack. Commits: `a67a6c9` pins just 1.58.0 in mise, `4855204` removes it ("one just pin"), `5783449` re-adds it "as the engine wants for a backend/ python stack; rust-just leaves the dev group", `c59efb1` re-pins 1.59.0 "the version the rust-just dev dependency had". `stack.tools-installed` failed once after the move (1.58.0 vs 1.59.0 minimum).
- Severity: **wastes time** (4 commits, a red row).
- Fix: one canonical source for `just`, stated in the rendered header and checked by one row; `stack.tools-installed` should compare to the rendered `set minimum-version`.

### 26. `[[module]] stack` is only `node` or `python`, and does not match `[[edge]]` names (new)
- Did: `module_decl.py: MODULE_STACKS = ("node", "python")`. `.config/blueprint.toml` has `[[module]] stack = "python"` and `[[edge]] to = "python-uv"`. Folders that are neither (the skill folder: markdown and workflows; shell checks; docs) cannot be declared; the first try with `[[module]] backend` was accepted only after reading the source.
- Severity: **cosmetic** to **wastes time**.
- Fix: one set of stack names across `[[module]]`, `[[edge]]`, `[profile]`; allow `stack = "docs"`/`"skill"` or an explicit `none`.

### 27. `gate.lint-paths-cover-python`, ruff `extend-exclude` and `stack.hidden-files` go in a circle (new)
- Did: `backend/pyproject.toml` has `lint-paths = [".", "../demo", "../frontend"]` (so the row sees `frontend/build_stamp.py` covered) and ruff `extend-exclude = ["../frontend"]` plus `force-exclude = true` (so ruff never lints it). `stack.hidden-files` (audit-only) reads the exclude and wants a reason in `.config/hidden-files/allow.toml`. That file does not exist; the backend agent called the warning "old" and left it. At 19:45 it still warns, now for two hiders (ruff `../frontend`, biome negation of `frontend/pnpm-lock.yaml`).
- Severity: **wastes time**; leaves an unfixed warn and a file that is covered on paper only.
- Fix: the cover row should read ruff's effective file list, not `lint-paths`; or fold `frontend/build_stamp.py` into `backend/tools/`.

### 28. A Python module not at the repo root is a second-class citizen (new)
- Did: `pyproject.toml` in `backend/` needs `../` in every tool path: `lint-paths`, `spell-paths = [".."]`, ruff `cache-dir = "../.cache/ruff"`, coverage `data_file = "../.cache/coverage/.coverage"`, pyrefly `project-includes = [..., "../demo"]`, deptry `extend_exclude = ["dist", "../demo"]`, `[tool.pytest]` `pythonpath`. Rendered steps are `uv run --project backend python -m gate_runner ...`.
- Expected: the standard that requires `backend/` to hold the pyproject should render for it.
- Severity: **wastes time**.
- Fix: defaults in the preset that resolve `../` for a module; `blueprint gate render` emits the paths.

### 29. The Python standard has no adoption ramp (new)
- Did: on a stdlib script folder the preset gave 1142 ruff findings and 837 pyrefly errors at once; the only knobs are per-file ignores, an all-or-nothing waiver per row, or a rewrite. The agent first reverted the pyproject because it "broke just typecheck and just test"; the owner overruled.
- Expected: a baseline file (existing findings frozen, new ones fail) with an expiry, like the waiver.
- Severity: **blocks** on a cheap path; here solved by 7 parallel workers (a luxury).
- Fix: `blueprint gate baseline` that writes ruff/pyrefly baselines and a row that fails when the baseline grows.

### 30. Coverage floor lives in three places; pytest runs twice (new)
- Did: `stack.python-uv.coverage` wants `--cov-fail-under` in the gate. The repo has `fail_under = 75` in `[tool.coverage.report]`, `[tool.blueprint.test] floor = 75`, and a `python-tests` recipe running `pytest --cov --cov-fail-under=75` inside `check-extra` (`052abe9`), while the rendered `test` step also runs the suite. Inference: the suite runs twice per `just check`. The decisions entry does not say why `test` was not enough.
- Severity: **wastes time** (minutes per gate).
- Fix: one source for the floor, and the row accepts `[tool.blueprint.test] floor` as the gate's own flag (the engine already passes it to `gate test-all`).

### 31. Rendered step inputs miss files the tests read (new, inference)
- Did: `.config/blueprint/step-inputs.toml` has `test = ["backend/*"]`. The Python tests also read `skill/sds-drift-review/SKILL.md` and `workflows/` (`test_skill_router.py`, decisions.md), `demo/`, and the committed bundle. A change only under `skill/` or `demo/` would not start the rendered `test` step (inference from receipts: "a step none of whose inputs changed is not started"). The duplicate `python-tests` in `check-extra` accidentally covers it.
- Severity: **cosmetic** here; a missed-test risk elsewhere.
- Fix: derive inputs from pytest's `testpaths` plus declared fixtures, or have `[[edge]]` declarations widen the inputs of the consuming module.

### 32. First push bootstrap loop: `hooks.beads-sync`, `backlog.sync-remote`, `backlog.no-duplicate-remote` (new)
- Did: `hooks.beads-sync` wants a `bd sync` hook at pre-push, post-merge, post-checkout. With no Dolt remote and no GitHub branch the first `git push` was blocked by that very hook. `backlog.no-duplicate-remote` then failed because `sync.remote` repeated the git origin (`cd2813a`, removed in `bc28060`).
- Workaround: `BD_DOLT_PUSH_OPTIONAL=1 git push -u origin main` (the hook's own escape), then `bd dolt push` and `bd sync`.
- Severity: **wastes time** (about 10 minutes of failed pushes and a fresh remote).
- Fix: the skill's start-of-repo sequence: remote first, `bd dolt push` second, hook last; or install the sync hook only once a remote exists.

### 33. `gate.default-branch` judges the checked-out branch in a worktree (new)
- Did: `the default branch is blueprint-adopt, the shelf and its tools assume main` (audit 12:10) while the repo's real default was `master`. The fix proposed (`git branch -m blueprint-adopt main`) would have renamed the feature branch.
- Workaround: the owner said "rename master to main - yes"; done in the main checkout.
- Severity: **cosmetic** (misleading evidence).
- Fix: read `refs/remotes/origin/HEAD` or `init.defaultBranch`, not `HEAD`.

### 34. The skill's `uv run blueprint ...` breaks once the pyproject is in `backend/` (new, hit while writing this file)
- Did: skill section 1 says "`uv run blueprint ...` in a repo that pins it". From the repo root of this worktree: `error: Failed to spawn: blueprint`. It works as `uv run --frozen --project backend blueprint ...`; the rendered justfile already does that. A run from `backend/` with `--repo ..` printed nothing and exited 0 (unexplained; I could not substantiate why).
- Severity: **wastes time** for every agent that follows the skill literally.
- Fix: the skill resolves the project folder from `[[module]]`; `blueprint` ships a root shim.

### 35. `stack.node.tests` and `stack.node.coverage` accept only vitest (new)
- Did: three jsdom suites (`frontend/tests/{ledger,parity,fix}_checks.mjs`, `pnpm test`) are the tests; the rows want vitest, headless, run once, plus a coverage floor.
- Workaround: two waivers (`052abe9`, until 2027-01-31, "porting them to vitest is a rewrite the owner has not asked for").
- Severity: **wastes time** (two permanent waivers).
- Fix: accept a declared `test` command that exits non-zero on failure; coverage row optional when no coverage tool exists.

### 36. `tools.pnpm-only` remediation is incomplete (new)
- Did: remediation says `pnpm import`, set `packageManager`. After that `pnpm install --frozen-lockfile` failed: `ERR_PNPM_FROZEN_LOCKFILE_WITH_OUTDATED_LOCKFILE` ("lockfile lacks packageManager metadata"), then offline `ERR_PNPM_BAD_CONFIG_DEP`. Fix needed: one online `pnpm install`, then `pnpm approve-builds --all` for esbuild (`pnpm-workspace.yaml allowBuilds`).
- Severity: **wastes time** (about 10 minutes).
- Fix: add both steps to the fix text.

### 37. Machine-state rows mix into a repo audit (new)
- Did: `stack.pytest-temp-base` reads the machine's pytest temp dir (audit-only by design, `concerns/python/pytest_temp.py`); `gate.clean-clone` time depends on load; `tools.uv-only` depends on ignored files (item 16). The backend agent's "after" audit: 3 warnings, all of these kinds, "owner cleanup".
- Severity: **cosmetic**, but a "green" depends on the machine.
- Fix: a separate `machine` concern, not counted in repo totals.

### 38. Shared fixtures between modules have no home (new)
- Did: the layout row's remedy lists `demo/` as something to move into the Python folder; three Node suites in `frontend/` read `../demo/...`. Decisions.md: "demo/ stays at the root for now ... moving it needs both sides in one change". `demo/ruff.toml` extends `backend/pyproject.toml`; `lint-paths` and `pyrefly` reach it by `../demo`.
- Severity: **wastes time**.
- Fix: a declared `[[shared]]` folder (fixtures) readable by two modules, excluded from the layout row.

### 39. `stack.node.types` (`noUncheckedIndexedAccess`) sat as a warn with no decision slot (new, now closed)
- Did: mid-run `noUncheckedIndexedAccess` gave 142 type errors, tsconfig was left alone (decisions.md: "stays off, a separate decision") and the `unproven-standard` warn was re-reported on every audit, with no waiver or bead. The 19:45 audit shows `stack.node.types` passing with the flag, so the gap was closed later in the frontend work.
- Severity: **wastes time** (until closed).
- Fix: an "unproven-standard" warn needs an accept/waive path like a fail; the skill should say what a warn means for the agent.

### 40. `framework.vite.*`: 6 locked rows, no standard for those roles (new)
- Did: the audit table lists `framework/vite` with 6 🔒 rows at every run ("blueprint has no standard for these roles"). Those are neither pass nor fail; they cannot be waived or accepted.
- Severity: **cosmetic**.
- Fix: show the six ids and the shelf bead that tracks them; do not count them in the denominator.

### 41. Relay and survey are required by the skill and were not produced (agent omission, shown as a flow gap) (new)
- Did: skill section 6: "No run ends without the relay"; `docs/blueprint/survey.md` and `blueprint relay --friction ...`. The session ended without either (`docs/blueprint/` did not exist). The handover instead asked for a `blueprint lacks:` list, tracked in the consumer's bead `fda-56m`; the skill says the bead belongs in the shelf.
- Severity: **cosmetic**.
- Fix: one place for friction: `blueprint relay` reads a consumer `docs/blueprint/feedback.md` (this file) and prints the block.

### 42. `gate.guards-have-red-tests` and the check scripts (new)
- Did: the row failed for `bundle_check.py`, `demo/build_demo.py`, `render.py` ("no test names ..."); fixed with `tests/test_guards.py` red tests (`4855204`). The row fires on file-name mention, so a test must name the script (inference from the row's wording "no test names").
- Severity: **wastes time** (about 30 minutes); the red tests are good.
- Fix: none needed beyond a clearer message; kept here because the row was correct and useful.

---

## 4. Structure and quality gaps nobody judged

Everything in this section passed or was invisible to blueprint. Each was found by the owner or by the agent after the owner asked.

### 4.1 Layout of code

| Gap | Evidence | What blueprint said |
|---|---|---|
| No `src/` layout row | `backend/sdsdrift/` sat beside the entry scripts until `4f5197f` | nothing |
| No tests-location row | tests were inside `scripts/` (shipped) at `skill/.../tests`, then `backend/tests`, then a root `tests/`; merged at 17:50 | nothing |
| No flat-folder or size row | `frontend/src` had 25 flat files; `App.tsx` 678 lines, `Panel.tsx` 366 (now 304 and 137); `layout.css` still 1376 lines | `[tool.shelf-size]` (code-file 400, function 80) applies to Python only; no TS row |
| No feature-folder or vertical-slice guidance | bead `fda-l9p` | nothing |
| Module detection vs reality | Python auto-detected at root while the code sat in `backend/` | row failed with a file list, not the cause (items 17, 21) |

### 4.2 Wasted work

| Work | Redone |
|---|---|
| Root `pyproject.toml` (12:54) | moved to `backend/` at 17:50 |
| Python in `skill/.../scripts` | to `backend/` (13:29), package (13:40), `src/` and `scripts/` (17:50): three moves in 5 hours |
| Hand-written justfile (12:16) | replaced by rendered parts (12:54) |
| `tests/` at root (4855204) | merged into `backend/tests` |
| `pandoc` mise pins, two waivers | removed when pandoc became a wheel |
| `rust-just` dev dep, mise `just`, again | 4 commits, item 25 |
| `import-linter` flat-folder waiver (13:12) | removed 28 minutes later (13:40) after the package split |

Cause (inference): blueprint gave the agent a rule set but not a target shape, so each decision was made locally. A target shape on day 1 would have saved most of these.

### 4.3 Naming

- `golden`: two meanings. `frontend/golden/` is the expected output of `golden_checks.mjs`; `tests/golden/` holds saved samples of formats earlier releases wrote and today's code must still read. Renamed to `frontend/tests/fixtures/parity.json` (`parity_checks.mjs`) and `backend/tests/fixtures/formats/` (`test_saved_*`) in `2446f9c` and `4f5197f`. No row on test naming (inference: out of scope for a standard, but "golden" invites a style entry).

### 4.4 Release content

- `build_zip.py` and `tests/` shipped to the BA with every gate green (item 22). Cause: blueprint has no concept of a released artifact. The repo built it with `build.py` and proved it with `doctor`; nothing judged "what is in the zip".
- Row proposal: `release.content`: a declared allow-list or deny-list for the artifact; fail on dev tooling (`build*`, `tests/`, `.git*`, `__pycache__`), on binaries (the repo's own guard refuses a NUL byte in the first 8 KB or a `.docx`, `.pdf`, `.png`, `.zip`, `.exe` extension), and on secrets (the repo has a leak guard against a filled `config.toml`).
- The repo's own guards (`backend/tests/test_release.py`) are a good model for what a row would ship.

### 4.5 Vertical slice

- The owner assumed blueprint prescribes it (bead `fda-l9p`); the engine and skill have no word for it. Evidence that no row can say it today: the repo is split by layer (`frontend/`, `backend/`, `skill/`), inside backend by command family (apply, render, prepare, serve, sync, store, doctor, testplan).
- Honest limits: the BA's commands, zip layout and the shared UI bundle make "one folder per feature that owns its UI, Python, tests and docs" a conflict with the layer folders the standard requires (`frontend/`, `backend/`). So a vertical-slice row is a design decision for blueprint (ADR 0034 vs slices), not a new check.
- What the repo ended with: slices inside each layer (frontend features with an `index.ts` entry; backend command packages with `cli` on top), enforced by dependency-cruiser and import-linter. That is a convention blueprint could render.

### 4.6 Agent-side mistakes (not blueprint's)

For the skill's "class each friction honestly" rule. These cost time and are not the engine's fault:
- Waived `layout.stacks-in-own-folders` on its own judgement, against the handover's "propose the moves as a table and ask the owner before moving the skill itself" (owner: "why didn't we extract backend to backend folder?", 10:17). The agent said so itself.
- Briefs for subagents carried raw `uv run ruff`, `pyrefly`, `lint-imports` commands (item 19).
- `git add -A` committed a stray file named `--help` (written by `testplan.py --help`; removed in `8092ab1`) and, after `bd init`, editor files.
- `git checkout src/model.ts` discarded uncommitted biome and knip edits (redone).
- Removed `ledger_checks.mjs.bak` without the owner's yes (`76c004a` restored it; `a528390` deleted it after the yes).
- Reverted the Python tooling commit without asking; the owner overruled.
- Did not use `[[module]] build` (item 23), did not write `.config/hidden-files/allow.toml` (item 27), set the clean-clone budget to 120 s and never raised it (item 8), shipped `build_zip.py` and tests in the zip (item 22).
- Produced no relay and no `survey.md` (item 41).
- Wrote `decided_by = "agent"` on both overrides and all waivers.

---

## 5. What I wish blueprint had done differently

### 5.1 Agent experience

| Wish | Why | Evidence |
|---|---|---|
| Session-start guidance to verify with `just` recipes | A raw `uv run ruff` passes while `just check` fails; receipts skipped | item 19; `just --list` already has the gate group |
| One command that explains a failing row with the exact fix | The audit table truncates evidence (`…`); the agent kept `grep`-ing rows with `cut -c1-230` | transcript; e.g. `blueprint explain gate.recipe-shadowing` |
| A "why is this row red and what is the smallest change" output | The row text for `layout.stacks-in-own-folders` lists files, not the cause (the root pyproject) | item 17 |
| `blueprint plan` that works from `PYTHONPATH` | the documented first path crashes | item 3 |
| `init` that does not write into the main checkout from a worktree | `bd init` | item 10 |
| `init --beads` and the remote ordering | first push blocked | item 32 |
| `blueprint check --diff` against the last run | the agent re-read the 100-row table every run | inference |
| A `blueprint baseline` for ruff and pyrefly | the cliff | item 29 |
| Rows that print the allowed alternatives (e.g. "or `[[module]] build`") | the supported feature was found in the source | item 23 |
| A fast `check --concern X --changed` | full `--audit` ran a clean-clone gate every time (3 to 10 minutes) | items 8, 37 |

### 5.2 Presets for a repo shape

This repo is: "agent skill + prebuilt UI + zip release for a machine without the toolchain". Blueprint has presets for no such shape. A preset would have said:

- `backend/` Python project with `src/`, `scripts/` (thin entry points), `tests/` beside `src/`, `tools/` outside the shipped part; the zip assembled from `scripts/` and `src/`, never `tests/` or `tools/`.
- `frontend/` Node project that builds into a committed folder (`[[module]] build`), with the feature-folder rules in dependency-cruiser.
- `skill/` folder: `SKILL.md` router, `workflows/`, `references/`, `README.md`, `VERSION`, no code.
- `release/` root files and a zip content row.
- A rule: nothing the release runs may need mise, just, pnpm or node on the target machine. AGENTS.md says this; blueprint has no rule that checks it.

### 5.3 Guidance for repos whose release runs on a machine without the toolchain

- Say which standard rows are maintainer-only and which are release rules. Here the mixing cost two decisions entries ("The release runs on a PC with Python alone" then "uv project") and a pile of "not in the zip" checks.
- Provide `release.proof`: a recipe slot that unpacks the artifact and runs `doctor` or `--help` with the dev toolchain off the PATH. The repo wrote it by hand (`backend/tools/build.py`: "unpacks the zip with Node off the PATH, `uv sync --frozen`, every script `--help` under `python -I`, `doctor`").
- Python version floor: the repo's `doctor.py` has to parse on the Mac's system Python 3.9 while the standard needs 3.12 (decisions: "Not fixed: the code uses `typing.override` (3.12), while the docs say 3.9+"). Guidance for a bootstrap script that runs before the toolchain would help.

### 5.4 Smaller things

- The skill is "disable-model-invocation": it only works when the owner types `/blueprint`; this onboarding ran from a handover file instead, and the handover asks for a different final report (audit counts, commit list, a `blueprint lacks:` list) than the skill (summary table, relay block, `survey.md`). A handover generated by blueprint itself would keep the two aligned.
- `check --audit` returns exit 1 on any ❌; useful in CI, annoying in the session loop (the agent wrote `echo exit $?` around every call).
- Row ids are great; add stable links to a doc page per row (the ADR numbers exist; the rows do not carry them in output).

---

## 6. What worked well

- The row table's "first to fix" column and the `fixed_by` split (auto, agent, owner) made triage quick.
- `blueprint gate render` produced a working `check` with receipts, a `blueprint` step, a `secrets` step and `lint-changed`; the gate passed from a clean clone at 12:24 (119 s).
- `tools.pnpm-only`, `stack.node.toolchain`, `secrets.scanner`, `hooks.*`, `backlog.strict-config`, `agents.bd-metrics-off` were accurate and the fixes were one-liners.
- `gate.clean-clone` caught a real failure: the first clean clone failed on `render_check` because the fresh clone lacked a git-ignored demo fixture; the repo's `conftest.py` now builds it.
- `gate.guards-have-red-tests` forced real red tests for the guard scripts.
- `[[edge]]` (node to python-uv via `backend/ui/BUILD`) captured the committed-bundle contract in one declaration and the row verifies it.
- import-linter contracts and the dependency-cruiser folder rules, once added, were enforced by the gate; the agent proved each rule by planting a violation.
- Honest verdict wording ("not checked is never a pass", "an unverified fix") made the agent re-run rather than assume.

---

## 7. Prioritised fix list for the blueprint maintainer (top 10 by value)

| # | Fix | Closes items | Value |
|---|---|---|---|
| 1 | Detection from `git ls-files`, any depth; never print "none detected" when a manifest is tracked; declared stack resolves to its manifest folder | 1, 2, 21 | The one place a green is a lie |
| 2 | Release-content row (`release.content`): allow-list or deny-list for the shipped artifact, binaries and secrets; slot for a proof recipe | 22, 4.4, 5.3 | Shipped maintainer tooling to a client with a green gate |
| 3 | Structure rows: `src/` layout and tests beside it (not inside the shipped folder), a file-count/size row for TS as well as Python, a folder rule rendered for dependency-cruiser and import-linter; decide and document whether vertical slices are a standard | 15, 20, 4.1, 4.5 | The owner's main complaint; saves the 5-hour rework |
| 4 | `blueprint plan` and every verb work from `PYTHONPATH`; test the documented no-install path | 3 | Skill section 1 is the documented route |
| 5 | A gate renderer that works for a node-only repo, or state the Python prerequisite in `init` | 4, 13 | Prevents a hand-written gate and a revert |
| 6 | One exemption mechanism in `.config/blueprint.toml` (waiver as alias), `expires` accepted as a string, message fixed | 12, 16, 24, 35, 39 | Cuts three formats to one |
| 7 | Document `[[module]] build`, `stack` names, and mention them in the row remediation | 6, 23, 26 | Removes an override, a string-matching hack, and a day of guessing |
| 8 | Worktree safety: `bd init`/`init --beads` use the main `.beads`, show git config scope, default-branch from origin, do not auto-commit editor files | 9, 10, 32, 33 | Writes outside the worktree today |
| 9 | Session-start guidance rendered into AGENTS.md and a hook: verify with `just` recipes; a `verify-with-just` row | 19, 5.1 | Cheap, affects every agent |
| 10 | Python adoption ramp (baseline) and module-relative path defaults | 28, 29, 27, 30 | The standard is unreachable for an existing stdlib code base without 7 workers |

Next in line: separate machine-state rows from repo totals (37), one canonical source for `just` (25), pnpm remediation completeness (36), `clean-clone` as a recorded ratio (8).

---

## 8. Open items I could not substantiate

- Whether the `[[module]] build` key in this engine snapshot (`bpnext-gc`, `module_decl.py:22`) would have closed items 6 and 12; I read it, I did not run it.
- Whether the `detection` override would replace the `tools.uv-only` waiver (item 16).
- Whether the 0.43.6 exactness fix covers pandoc (it does not by its CHANGELOG, item 5).
- Whether pytest really runs twice per `just check` (item 30) and whether the `test` step input misses `skill/` (item 31): both read from the justfile and the rendered inputs, not from a timed run.
- Why a run of the audit from `backend/` with `--repo ..` printed nothing and exited 0 (item 34).
- The 19:45 audit's `tools.uv-only` shows both as a live waiver and as "unused" in the worktree, consistent with item 16.
