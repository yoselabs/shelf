# Blueprint gap assessment, 2026-12-21

Read-only. Nothing was changed in any repo; this file is the only write.

## 0. Baseline and method

| Item | Value |
|---|---|
| Shelf code read | `origin/main` `bc414b94` (blueprint 0.45.3). This worktree is at 0.43.13, so every `shelf:` path below means `origin/main`, not the files beside this report |
| Consumers read | `origin/main` of each, cloned into the session scratchpad: fda `db1fa3e`, a2kay `d11e1c7e`, ogy `b79cf522`. Homelab: one `git show` only |
| Runs | bare `blueprint` in each scratch clone (pinned engine: fda 0.45.0, a2kay 0.44.5, ogy 0.44.5); fda again with the `origin/main` engine through `PYTHONPATH`; `--audit` once, on a copy of the fda clone with the `hooks.no-tests-at-commit` override removed (clean clone 263 s) |
| Trust | clones trusted through `MISE_TRUSTED_CONFIG_PATHS`; I never ran `mise trust`. Side effect to know: at 18:34 the four scratch clones appeared in `~/.local/state/mise/trusted-configs` anyway (58 scratchpad entries there in all). Which command wrote them is not established |
| Beads | `bd list --all` from the shelf main checkout, 971 lines, open and closed |
| Not run | shelf itself bare (no cheap worktree-free checkout of `origin/main`); a2kay and ogy with the 0.45.3 engine (the `PYTHONPATH` route failed, see A2 row 9) |

Marks: **verified** = I ran it or read the line today. **reported** = taken from a doc or the brief, not re-run.

## 1. Verdict

1. The release is the test. Ten blueprint tags in 27 hours (0.44.0 at 12-20 13:37 to 0.45.3 at 12-21 16:52), most of them fixes found by a consumer upgrade after the tag (CHANGELOG 0.44.1, 0.44.4, 0.44.5, 0.45.1, 0.45.2, 0.45.3 say so). The two pre-tag guards cannot catch that class: the smoke never runs `apply`, and the corpus does not contain fda or ogy.
2. Exceptions are self-service. 20 exceptions written by agents across fda (14), a2kay (3) and ogy (3), all 20 expiring on one day (2027-01-31). The row that demands the owner's yes is audit-only, so bare `blueprint` says `0 fail` in all three.
3. Two rows are excepted in two or more repos. By the owner's own rule that is a blueprint defect, not consumer debt: `layout.service-structure` (3 of 3) and shell `detection` (fda, a2kay, shelf). A third, `gate.clean-clone`, is excepted only in fda but judges against a number each repo picks (120 to 1204 s).
4. Most of fda's overrides need no new blueprint feature. One is dead (verified), one has existing blueprint features that should replace it (read, not run), four the owner refuses (his 12-21 words in `fda-exceptions-challenge-prompt.md`), and the `test` one guards the Python suite against an incident that happened in a Node suite.
5. The brief's count is wrong: fda has 9 overrides and **5** waivers, not 2. Three more waivers sit in `backend/pyproject.toml`.

## 2. A. Gaps in blueprint

### A1. Exception matrix (verified, `origin/main` of each consumer)

| Row | fda | a2kay | ogy | shelf | Reading |
|---|---|---|---|---|---|
| `layout.service-structure` | waiver, agent, 12-20 | waiver, agent, 12-20 | waiver, agent, 12-20 | not checked | 3 of 3. The row landed as a hard fail and every consumer waived it the same day. Blueprint defect (ramp missing, node premise wrong: bead `.208` open) |
| `detection` (shell) | override `backend/tests` | 2 overrides (`build_app.sh`, `update.sh`) | none; shell stack on from `evals/naming/v2/*.sh` | 2 overrides (`evals`, `convert-md/bench`) | 3 of 4. Premise "a `.sh` file means a shell stack" is wrong |
| `gate.clean-clone` | unscoped override, budget 120 s, measured 263 s today | budget 228 s, a documented measurement (153 s under load) | budget 1204 s | budget 240 s, 460 s reported (`owner-decisions.md` D21) | One repo excepts it. The budget is a hand-kept number: stale in fda and shelf, 20 minutes in ogy. fda's override has no scope, so it also excuses a clone that fails |
| `gate.recipe-shadowing` | 6 overrides | none | none | none | fda only; see A3 |
| `hooks.no-tests-at-commit` | override, **dead** | none | none | none | Row already allows `just test`; verified by deleting the override: still 113 pass, 0 fail |
| `stack.node.tests` / `framework.vite.tests` / `stack.node.coverage` | 3 waivers | none | n/a | n/a | fda debt; but two rows judge one fact (vitest), so one gap costs two waivers |
| `tools.uv-only` | waiver, unused in a clone | none | none | none | Fires only on a git-ignored folder in the main checkout |
| `stack.shelf-sources` | none | none | waiver (own-tag packages) | n/a | ogy writes 3 waivers and bare reports 2 in effect, so one is already unused; this one is the likely one (ogy is on 0.44.5, which unified the tags). Bare does not say which (gap 5) |
| `layout.stacks-in-own-folders` | none | none | waiver since 12-04 | n/a | Second renewal; the move is never scheduled |
| `tools.base-ui`, `stack.node.spelling` | none | 2 waivers, agent, 12-20 | n/a | n/a | "unproven-standard" rows waived instead of ruled on |
| `gate.no-ci`, `python-range` | none | 2 overrides, owner | none | none | Real shape exceptions, owner-confirmed. The only ones that fit the owner's stance |

Totals: fda 9 overrides + 5 waivers; a2kay 4 overrides + 3 waivers; ogy 3 waivers. `decided_by = "agent"` on all of fda's 11 in `blueprint.toml`, all 3 of a2kay's waivers, ogy's 1 in `blueprint.toml`.

### A2. Ranked gaps

Ranked by cost to the owner. "Bead" = exists (id) or **new**.

| # | Gap | Evidence | Kind | Bead |
|---|---|---|---|---|
| 1 | Pre-tag proof does not exercise what breaks. `consumer_smoke` runs one consumer (a2kay), `gate test` collect-only and bare `blueprint`; it never runs `apply`. `.209`, `.210`, `.212` were all defects of an apply fix | `shelf:tools/consumer_smoke/consumer_smoke.py:4-8,30`; CHANGELOG 0.45.1, 0.45.3 | process | `81y4.2` covers "one command", not the coverage: **new** |
| 2 | The corpus omits the consumers that matter. `corpus.toml` lists 42 repos; `fda-docs-agent`, `ogy` and `iorlas-delegate` are not in it. It also judges whatever is checked out in `~/Workspaces/<repo>`, not `origin/main` | `shelf:.config/corpus-diff/corpus.toml` (grep count 0); `corpus_diff.py:52` | process | **new** |
| 3 | The runbook only demands reading `passing -> failing`. 0.45.2 and 0.45.3 moved rows `not checked -> failing` and `not set up -> failing` (eight repos on `framework.vite.surface-integrity`); the CHANGELOG calls all eight "a real gap" with no per-repo line | `shelf:docs/runbooks/release-blueprint.md` step 2; CHANGELOG 0.45.3 last bullet | process | **new** |
| 4 | `layout.exceptions-confirmed` is audit-only, so the ADR 0042 rule is not enforced in the loop anybody runs. fda bare: `0 fail`; fda `--audit`: this row fails. The stated reason is fair for the commit gate ("the owner's answer is not something the per-commit gate can wait on") and wrong for bare `blueprint`, which is the report the owner reads | `shelf:concerns/layout/exceptions.py:3-5,48`; scratch runs | premise | **new** |
| 5 | Dead exceptions are computed and not shown. `runner.py` builds "override is dead" and "waiver is unused"; bare `blueprint` printed neither for fda's dead override and unused waiver, in text, `--json` or `--audit`. The 12-15 engine did print it | fda pinned engine `runner.py:266,280`; scratch runs; `feedback.md` line 25 | engine | **new** |
| 6 | Bare output hides the exceptions. One line, `exceptions in effect: 9`, no ids. ogy prints `exceptions in effect: 0` beside `2 waiver`: the line counts overrides only | scratch runs | engine | **new** (with 5) |
| 7 | Shell standard: detection fires on any `.sh`, and the standard asks for shfmt, shellcheck and bats but renders only `scripts` (shellcheck). ogy hand-writes `shfmt` and `shell-test`; shelf hand-copies `scripts` | `shelf:packages/blueprint/src/blueprint/just/shell.just:7,16`; ogy `justfile:55,62`; A1 | row + recipe | **new** |
| 8 | No memory cap on a gate step. What exists: gate-runner's `test` has wall and idle limits that stop the tree (Python units only); `any-proc` `Limits(memory_bytes=)` is `RLIMIT_AS`, which macOS refuses (its README says the spawn goes ahead without it); `any-dev` polls tree RSS for a dev session. What is missing: a polled tree RSS and footprint cap around any step, Node ones included. One incident (130 GB) produced a 302-line guard, a 58-line runner, 6 overrides and a guard-wrapped hook | fda `backend/tools/guard.py`; `shelf:packages/any-proc/README.md:15,38`; gate-runner catalog line; `any_dev/daemon.py:165` | recipe | `81y4.3` |
| 9 | Help text and behaviour disagree on the no-install route. `--help` prints `PYTHONPATH=<shelf>/packages/blueprint/src python3 -m blueprint --repo .`; on a2kay and ogy it stops at "agent-doc templates unavailable: any-knowledge is missing ... invoke `uv run blueprint`" and prints no report. It reads as a deliberate refusal; then the help line must go, or say when it works (it worked on fda) | scratch run, engine `bc414b94` | engine | `.75` closed: **new** |
| 10 | The pinned engine silently did not judge. In seven bare runs across the three clones: "the pinned blueprint could not judge the render (exit 3); judged with the running engine", State `current`, exit 0. **Cause not established.** What I saw: it happened while the clones were trusted only by env var and stopped once `mise trust --show` called them trusted; the child's env is an allowlist without `MISE_TRUSTED_CONFIG_PATHS`. I could not reproduce it afterwards. The defect that stands either way: the fallback reason is an exit code, not the child's stderr | `upgrade_steps.py:63-96`; `pinned_render.py:105`; scratch runs | engine | **new** (reproduce first) |
| 11 | Committed-artifact verify exists four times: `[[module]] build` (a `diff -r` of a rebuild, so fda's extra `BUILD` stamp file would fail it: read, not run), `[[tool.blueprint.gate.generated]]` (looks like the fit: read, not run), `[[edge]] via`, and `framework.vite.surface-integrity` matching the literal `--emptyOutDir`. The shadowing row's remediation names none of them | `module_decl.py:22-44`; `node_gate.py:305-312`; `generated.py:1-14`; a2kay uses both rendered forms | row | `.68` closed (docs only): **new** |
| 12 | `check-extra` is the only extension point and it is serial and unkeyed. fda's cold gate is 160 s because the Node suites (90 s) and the style ledger (57 s) queue in it; ogy puts `shfmt shell-test kb` there | fda `justfile:17-20`, override reason for `gate.clean-clone`; `gate_recipes.py:17` | recipe | `.106` open (extras via sub-config); `.152` open |
| 13 | Opt-in rows are silent. `release.content` was built from fda's incident (shelf-nbmm.67); fda declares no `[[release]]`, so the row is "not applicable" there and `build_zip.py` keeps its own leak guard | `concerns/release/content.py:1-13`; fda `blueprint.toml` has no `[[release]]` | row | **new** |
| 14 | Exceptions live in two files with two syntaxes. `[[override]]` and `[[tool.blueprint.waivers]]` both in `.config/blueprint.toml`, waivers also in `pyproject.toml`; fda and ogy use both homes at once | `waivers.py:3-6`; fda `backend/pyproject.toml:319-335` | engine | `.60` open (TOML shape) covers part |
| 15 | Detection counts a mise lock folder as a node service: a2kay reports `.config/mise/locks/npm-dclint/3.1.0 (node)` | a2kay scratch run (pinned 0.44.5; not re-run on 0.45.3) | detection | **new** |
| 16 | Hook entries drift. a2kay's `secret-scan`, `shelf-guard`, `preset-drift` hooks run `uv run --project backend` without `--frozen`; fda's have it. Rendered text, not a constant verb | a2kay `.config/pre-commit-config.yaml:67,75,83`; `consumer-scripts.md` candidate 3 | recipe | none found: **new** (spike) |
| 17 | Test-unit `reads` cannot be shared. fda repeats one 8-line glob list in two units and a third time in `gate-inputs.toml` | fda `backend/pyproject.toml:301-317`, `.config/gate-inputs.toml` | config | `81y4.4` open (step inputs) covers part |
| 18 | Cold machine cannot start | `evidence/clean-room.md` (reported) | onboarding | `81y4.5` |
| 19 | No record of what the owner decided. `owner-decisions.md` is a set of recommendation cards (45 by `blueprint-reflection.md`), each with an open `Answer:` line (its header says nothing in it is decided). fda's 11 exceptions in `blueprint.toml` carry `decided_by = "agent"` and no `confirmed_on`. `bd search "owner delegation"` finds no bead; the phrase is only in waiver reasons and in `.199` | `owner-decisions.md:3`; fda `.config/blueprint.toml` | process | `81y4.7` open |

### A3. fda's exceptions: what each needs (verified unless marked)

| Exception | Verdict | Why |
|---|---|---|
| `gate.recipe-shadowing` / `frontend::build` | consumer fix with an existing feature (to prove, not run here) | Declare `[[tool.blueprint.gate.generated]]` with `outputs = ["backend/ui"]`, or `[[module]] build = "backend/ui"` once the build itself writes the stamp. Blueprint part: gap 11 |
| `gate.recipe-shadowing` / `test` | delete now; cap is `81y4.3` | The incident was a jsdom suite, which `pnpm test` runs, not this recipe. This recipe is the Python suite: peak 1918 MB, 65 s by fda's own measurement (`justfile` comment), and gate-runner already stops a hung tree on wall and idle time. Same lack of evidence as the four below |
| `gate.recipe-shadowing` / `frontend::lint`, `types`, `deps`, `arch` | delete | Owner refuses (12-21, challenge prompt); no measurement for any of the four |
| `detection` / `backend/tests` | consumer fix plus gap 7 | 349 lines of `.sh` run under pytest; rewrite as pytest. The row still needs the fixture notion for a2kay and shelf |
| `hooks.no-tests-at-commit` | delete | Dead. Row fixed by `.125` |
| `gate.clean-clone` | delete, gap 12 | Owner refuses (12-21). Unscoped: also excuses a failing clone |
| `framework.vite.tests`, `stack.node.tests`, `stack.node.coverage` | consumer debt | Port to vitest. Two rows for one fact is blueprint's |
| `layout.service-structure` | consumer debt plus gap in A1 | `.199` |
| `tools.uv-only` | delete | Unused outside the main checkout; `.78` closed |

### A4. The 42-item consumer report, triaged

Closed by a bead and not re-verified here: 1, 2, 4, 7, 9, 10, 11, 12, 13, 19, 21, 26, 27, 28, 29, 30, 31, 32, 33, 36, 37, 38, 39, 42 (beads `.65`, `.68`, `.69`, `.71`, `.72`, `.76`, `.77`, `.78`, `.84`, `.92`, `.108`, `.186`).

| Item | State today |
|---|---|
| 3 (`PYTHONPATH`) | `.75` closed; broken again on a2kay and ogy (gap 9) |
| 5 (two-component pins) | 0.44.5 fixed registry backends; a core-tool pin like `pandoc 3.14` not re-tested |
| 6, 23 (`--emptyOutDir`, `[[module]] build`) | 0.45.3 dropped the `outDir` demand; the literal flag match stays; fda still overrides (gap 11) |
| 8 (budget) | `.71` closed; budgets are still self-set numbers (A1) |
| 14 (tracked generated file) | Feature exists (`gate.generated`); fda does not use it |
| 15, 20 (structure) | Row exists; waived by every consumer (A1) |
| 16 (`uv-only` reads ignored files) | `.78` closed; fda's waiver not removed |
| 17 (`stacks-in-own-folders`) | ogy still waives it |
| 18 (shell at depth 3) | Open, got wider in 0.43.12 (any depth). No bead (gap 7) |
| 22 (release content) | Row exists; fda does not declare it (gap 13) |
| 24 (three exemption mechanisms) | Open (gap 14) |
| 25 (one `just` pin) | `.93` not checked |
| 34 (`uv run blueprint` from the root) | fda recipes carry `--project backend`; the skill text not checked |
| 35 (vitest only) | `.78` closed; fda still waives |
| 40 (locked vite rows) | `.113` in progress |
| 41 (relay and survey) | `.12` open |

## 3. B. Code consumers wrote that blueprint or shelf should supply

| Consumer | File | Lines | Covered by | Verdict | Render it? |
|---|---|---:|---|---|---|
| fda | `backend/tools/guard.py` | 302 | partly: `stream-proc` (own session, tree kill, wall and idle timeouts, peak RSS after exit), `any-dev` (polled RSS cap, dev sessions only). Not covered: a polled RSS and macOS footprint cap on an arbitrary command; `any-proc`'s memory limit does not work on macOS | Extract the polled cap into `stream-proc`, one implementation for gate-runner and any-dev. Trigger: typed too much. `81y4.3` | yes, a `[gate.guard]` table wrapped around rendered steps |
| fda | `frontend/tests/suites.py` | 58 | same | Goes with the guard, or with vitest | no |
| fda | `frontend/mod.just` wrappers of `lint`, `types`, `deps`, `arch` | 24 | rendered recipes | Delete | already rendered |
| fda | `frontend/scripts/build_stamp.py`, `backend/tests/bundle_check.py`, `hooks/ui-bundle`, `frontend/mod.just` `build` | 62 + 21 + 14 + 3 | `gate.generated`, `[[module]] build` | Mostly delete. Keep only what the shipped zip checks without Node (`doctor`) | yes: the verify step; **new**: a "rebuild and stage" commit hook for a committed build |
| fda | `backend/tools/release.py`, `build.py`, `build_zip.py` | 281 + 245 + 213 | nothing. Shelf has the same shape in `tools/release_blueprint`, `tag_package`, `tag_check` (609 lines); a2kay in `owner_install.py` (204) and `archive-verify` | Extract `any-release`: clean-main preconditions, version bump, tag, checksum, "prove the artifact with the toolchain off PATH". Staging rules stay the product's. Trigger: glue, third copy | a `[[release]]` declaration plus `release.content`; not the script |
| fda | `backend/tools/dev.py`, `frontend/scripts/dev-server.mjs`, `shell-plugin.mjs`, `.config/dev.toml` | 215 + 29 + 52 + 43 | `any-dev` owns ports, restarts, logs | Keep: what is left is the product's seed and render. Drop the guard wrapper on `dev-reset` | `dev.just` is rendered |
| fda | `demo/build_demo.py`, `build_edge.py`, `build_states.py`, `make_dummy_case.py` | 122 + 222 + 212 + 344 | none; `any-recorded-fixture` is a different thing | Keep, product fixtures. The 4-line `fixtures` recipe is the gap: no way to declare "git-ignored inputs a step needs" | yes, as `needs` on a declared extra step (gap 12) |
| fda | `backend/tests/smoke.sh`, `export_test.sh`, `sync_test.sh` | 117 + 119 + 113 | pytest | Rewrite in the consumer; removes the `detection` override | no |
| fda | `backend/tests/style_ledger.py`, `ledger_gate.py`, `shots_diff.py` | 179 + 417 + 111 | `any-browser` is page rendering for scraping, not a test harness | Keep for now. a2kay has the same need (`a11y`, `ui-browser` on Playwright): second consumer, so a rendered browser-check step is due | yes, a step slot with "skips without Chrome" semantics; not the checks |
| fda | owner hooks `python-tests`, `biome` (guard-wrapped), `typos`, `ui-bundle` | about 30 | not checked whether the node profile renders biome and typos hooks | Check before the challenge session | likely |
| a2kay | `tools/check_dockerfile_pins.py` | 138 | `blueprint.recipes.check_dockerfile_pins`, which the rendered `images` step runs (`images.just:13`) | **Blueprint wrote it** (`blueprint.receipt.toml:35`, `init.write-files`, 0.44.5) and no recipe, hook or other file in the tree names it. Blueprint defect: stop writing the copy, delete it on apply | already rendered |
| a2kay | `justfile` `install` | 4 | `workspace-init` (pnpm install since 0.45.1) | Delete after the 0.45.x upgrade; `playwright install` needs a home | yes |
| a2kay | `tools/owner_install/owner_install.py`, `update.sh` | 204 + 65 | `launchd-agent` for the agent half | `any-release` candidate (install from the lock) | no |
| a2kay | `backend/tools/contract/contract.py`, `ui_vault.py` | 372 + 170 | uses `gate.generated` | Keep. This is the model fda should copy | already |
| a2kay | `.config/dev.toml`, Vite proxy block | 28 + 8 | `any-dev` | Keep. **Not on main**: branch `chore/blueprint-0.45.2-dev` (`f4bdbd2a`) | rendered |
| ogy | `justfile` `shfmt`, `shell-test` | 14 | nothing rendered | Blueprint gap 7 | yes |
| ogy | `tools/gate_times.py` + recipe | 105 | gate-runner knows queue time (`.127`) | Promote into gate-runner as a report | yes, a `gate-times` recipe |
| ogy | `tools/temp_leftovers.py` + `check-private-tmp` | 70 + 11 | adjacent to `stack.pytest-temp-base` | Promote: "a gate run leaves nothing in TMPDIR" is generic | yes, audit-only |
| ogy | `justfile` `check-all` (`uv run pytest --cov`) | 2 | blueprint renders `check-all` when the repo opts in (`settings.release_gate`, `render.py:340-342`); ogy has not, so there is no collision | Replace with the setting. Today it is a raw `pytest` beside the gate's own test step | yes, on opt-in |
| ogy | `tools/eval_named.py`, `lens_text.py`, `scratch` recipe | 70 + 67 + 8 | none | Keep, product | no |
| homelab | pinned `blueprint-v0.22.0` with `any-gate` (since renamed) | n/a | n/a | Not assessed; 23 minors behind | n/a |

Lines a consumer could drop if rows 1 to 4 of the fda block land: about 480 (fda), 138 + 4 (a2kay), 16 (ogy).

## 4. C. The ten changes worth most

| # | Change | Problem | Evidence | Generic fix | Size | Benefits | Bead |
|---|---|---|---|---|---|---|---|
| 1 | Release candidate proven by `apply` on real consumers | Ten tags in 27 hours; every defect found after the tag | A2 rows 1 to 3 | Smoke takes a list (fda, ogy, a2kay), each in a throwaway worktree of `origin/main`: bare, `apply --approve`, bare again (empty plan), `just check`. Corpus adds fda, ogy, delegate and judges `origin/main`. Runbook: every verdict move gets one line per repo | M | all | `81y4.2` (extend), `.11`; coverage part **new** |
| 2 | Exceptions visible in the bare run, owner-gated after a grace period | 20 agent-written exceptions, one cliff date, dead ones hidden | A1; A2 rows 4 to 6 | Bare always prints a table: id, scope, who, days left, dead or live. Unconfirmed stays out of the commit gate for N days after `since` (the owner needs time to answer), then fails. Dead = a row with a delete fix `apply` runs. Cost: every consumer's bare run turns red on upgrade, so it lands as a warning first (ADR 0018) | S | all | **new**; `bead` field is `.12` D16b |
| 3 | Memory cap on gate steps | 302 + 58 lines and 6 overrides in fda | A2 row 8 | Polled tree RSS and footprint cap in `stream-proc`; gate-runner applies `[gate.guard]` limits per step beside the wall and idle limits it has; any-dev uses the same code. Open question for the bead: nothing OS-level works on macOS, so polling is the design, with its overshoot | M | fda now, every node repo | `81y4.3` |
| 4 | Shell standard fits real repos | Overridden in 3 of 4 repos; 2 of 3 tools not rendered | A1; A2 row 7 | Shell stack = a script a recipe, hook or shipped artifact runs; scripts under a tests, evals or bench folder are fixtures (still shellchecked by `scripts`). Render `shfmt` and `shell-test` | M | fda, a2kay, ogy, shelf | **new** |
| 5 | Structure row with a ramp and per-stack premise | Waived by all three consumers on day one | A1 | Land as a ratchet (`gate.ratchets` already exists): today's counts frozen, shrink-only. Test files get their own cap. Node layout per ADR 0043 | M | all | `.208`; ramp part **new** |
| 6 | One committed-artifact mechanism | Four overlapping ones; fda hand-rolled a fifth | A2 row 11 | `generated` is the engine; `[[module]] build` becomes sugar for it; the vite row judges the rendered step, not a flag string; remediation names the declaration; optional rebuild-and-stage hook | M | fda, a2kay | **new** |
| 7 | Declared extra steps | `check-extra` serial and unkeyed; fda cold gate 160 s; ogy the same shape | A2 row 12 | `[[step]]` in `blueprint.toml`: name, command, reads, needs. Rendered beside the other steps, keyed by inputs, parallel | M | fda, ogy, a2kay | `.106`, `.152` |
| 8 | Clean-clone judged against a measurement | Hand-kept budgets go stale (fda 120 s against 263 s, shelf 240 s against 460 s reported) or absurd (ogy 1204 s); an unscoped override hides a broken clone | A1 | The row records the last green time itself (receipt), fails on a ratio regression, and an override can excuse time but never a red clone | S | all | **new** (`.71`, `.183` closed) |
| 9 | Engine honesty: no-install route, pinned judge, detection, a file nobody runs | Four defects seen in one sitting; one has no established cause (row 10), one was seen on 0.44.5 only (row 15) | A2 rows 9, 10, 15; section 3 a2kay row | Test every `--help` route against a repo with agent docs; the pinned fallback prints the child's stderr and is not exit 0; skip `.config/mise/` in detection; apply never writes a checker copy the rendered step does not run | S | all | **new** x4 |
| 10 | `any-release` | Third hand-written release tool (fda 739 lines, shelf 609, a2kay 204) | section 3 | Extract from shelf's own `tools/release_blueprint` + `tag_package`; blueprint suggests `[[release]]` when it sees a build-to-zip or wheel recipe | L | fda, a2kay, shelf, task-loop | **new** (`81y4.8` does not list it) |

Already filed and still right, not repeated above: `81y4.5` (cold machine), `81y4.4` (step inputs), `.60` (one TOML shape), `81y4.7` (decision recorder), `81y4.16` / `.17` (any-dev).

## 5. What is not being thought about

| Blind spot | Why it costs |
|---|---|
| 2027-01-31 | 20 exceptions in three repos expire on one day. Every gate goes red together, and the cheap way out is another round of agent-written renewals |
| Fleet skew | homelab on 0.22.0, task-loop on 0.14.0, a2kay and ogy on 0.44.5, fda on 0.45.0, a2kay's 0.45.3 on an unmerged branch. "Every repo follows blueprint" is true for no two repos at the same version. Nothing pushes an upgrade; `.6` is open |
| One snapshot tag for every package | Consumers pin all shelf packages at `blueprint-vX`. A fix in `any-dev` or `verbs` needs a blueprint release, which is why there were ten. Releases will keep that rate as more packages join |
| Decisions with no record | About 45 decision cards sit with open `Answer:` lines; whatever was said aloud lives in a prompt file and in waiver reasons. The decision queue is longer than the defect queue, and `81y4.7` is P2 |
| "Owner delegation" as a reason | The phrase is in 5 waivers dated 12-20 (fda 2, a2kay 3), each with `decided_by = "agent"` and no `confirmed_on`. I found no bead or doc that records what was delegated or its limits. If it was given, write it down once; if not, these are self-issued |
| Proof on one machine | No CI by design (`gate.no-ci`), so every release is proven on one Mac with warm caches and trusted configs. `clean-room.md` says a cold machine fails before blueprint starts |
| Blueprint's own size | 27,432 lines of Python under `packages/blueprint/src`. Each of the ten releases touched it. The extraction pass (`81y4.8`) is P3 |
| Premature rows | Five `dev.*` rows shipped as "provisional, extracted from one consumer" and needed three patch releases. ADR 0018 says a new row warns first; rows changed to start failing are not covered by it |
| The 130 GB suite | The cap is being generalised; nobody has a bead for why jsdom allocated 130 GB in 48 s |
| Files blueprint writes that nothing runs | a2kay's `tools/check_dockerfile_pins.py` is in the receipt as created by apply. Nobody audits the write list for dead weight; `consumer-scripts.md` found "no wholly dead file" a day earlier |

## 6. Corrections for `fda-exceptions-challenge-prompt.md`

- 14 exceptions, not 11: add waivers `stack.node.tests`, `stack.node.coverage`, `tools.uv-only` from `backend/pyproject.toml`.
- Row 2 (`test`): the 130 GB incident was a Node suite; the wrapped recipe is the Python suite, which gate-runner already bounds on wall and idle time. Treat it like rows 3 to 6 unless a Python memory number exists.
- Row 8 is not "a row defect to recognise": the row already recognises it. Delete the override.
- Row 1 first hypothesis ("no generic verify mode") is false: `gate.generated` and `[[module]] build` exist. The gap is that `build-check` cannot carry the stamp file and no remediation points at either.
- Run the session against 0.45.3, not fda's pinned 0.45.0: the 0.45.3 engine already plans a re-render and a pin move there.

## 7. Not verified

- Whether `status.py` drops notices by design or by accident (gap 5): seen in output, code path not traced.
- Gap 10: cause not established, not reproducible after the clones became trusted.
- Gap 11 and the `frontend::build` verdict: read from `node_gate.py` and `generated.py`, not run on fda.
- Gap 15 on 0.45.3.
- "`consumer_smoke` exited 1 when a2kay was behind" and "seven repos" on surface-integrity come from the brief; the CHANGELOG says eight.
- Whether the node profile renders biome and typos hooks (section 3).
- homelab beyond its pin.
