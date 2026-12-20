# Owner decisions: blueprint-next (epic shelf-nbmm), one pass

Written 2026-12-20 by an agent (Fable pre-assessment). Nothing here is decided: every "Selected" is a recommendation until the owner answers. An answer is recorded verbatim in the bead, by the session that hears it.

How to answer: each card ends with `Answer:`. `yes` takes the selected option; a letter takes another option.

Evidence base:
- Blueprint source: `origin/main` 8238a0fa (PR 548), run read-only against the scratch clone `proof5-a` (fda-docs-agent HEAD 3ba15e1 after Run 5's apply). The real repo was not touched.
- Run 5's numbers come from `evidence/proof-fda-docs-agent.md` as it stands in this worktree: that section is uncommitted and not on `origin/main` (N6).
- Beads read with `bd show`; code read on `origin/main`. This worktree is 25 PRs behind main, so file paths below mean `origin/main`.

Words used:
- **row**: one blueprint check plus its fix.
- **audit-only row**: a slow or machine-dependent row that runs only with `blueprint --audit`.
- **override / waiver**: a recorded exception in the consumer's `.config/blueprint.toml` (reason, expiry, `decided_by`).
- **pinned engine**: the blueprint version the consumer's lock file names, as opposed to the one that happens to run.
- **clean clone**: a fresh `git clone` of the repo in a temp folder where `just check` is run, timed against a budget (`clean-clone-seconds`).
- **digest**: the short hash bare `blueprint` prints; `apply --approve DIGEST` refuses if the plan changed since.
- **provisional / evidenced**: status of a stack profile (the tool list per stack). A red row from a provisional profile is handed to the owner with the prefix `unproven-standard`.
- **shim**: a package that only re-exports another package's names so old imports keep working.

Tags: AGREE (with your pick) · DISAGREE · NO PICK (you asked a question, this is my answer) · NEW (you did not list it).

Batch answers: a bare `yes` is safe on AGREE cards. On DISAGREE cards `yes` takes my option over your pick, so read those first. On D19 and D24 `yes` adds conditions to what you proposed.

## Summary

| ID | title | selected option | tag | one-line why |
|---|---|---|---|---|
| D1 | fda row `layout.service-structure` | Fix the row (a dotfile tool config is not source), then move 3 files into `frontend/scripts/` | DISAGREE | It is about 4 frontend files, not the backend; 1 is a false positive |
| D2a | hidden files: allow entries | 2 entries only (`frontend/tests/fixtures`, `.dev`) | NO PICK | Only 2 of 9 findings are legitimate hiding |
| D2b | hidden files: close real holes | Give the row a fix; apply widens the lint to `frontend/tests`, the tooling folder, `build_stamp.py` | NEW | 9 test suites and the dev server are linted by nothing |
| D2c | hidden files: row noise | Blueprint stops asking about lock files, tool configs, ignored paths | NEW | 5 of 9 findings are blueprint defects |
| D3 | fda row `framework.vite.tests` | Waive until 2027-01-31; fix the duplicate row | DISAGREE | Promoting the standard does not make the row pass: fda has no vitest |
| D4 | `mise trust` on the real fda repo | Yes, after reading one file | AGREE | The config is 10 tool pins, nothing that runs code |
| D5 | promote node and shell profiles | Node after one planted-red run; shell stays provisional | DISAGREE | Node lacks a red run; fda switched the shell standard off |
| D6 | binary-assets standard | Drop | AGREE | No consumer has the pain; fda tracks 1 binary file |
| D7 | fda's 12 exceptions | Confirm 5, refuse 5, delete 2 | DISAGREE | "Waivers" is 9 overrides + 3 waivers, all `decided_by = "agent"` |
| D8 | digest bound to one clone | Do not bind: take file ids out of the digest | NO PICK | A file rewritten with the same content changes the digest today |
| D9 | release-impact hardcoded | Not your decision: agent wires it | DISAGREE | The inventory exists and is packaged |
| D10 | exit code when output dies after a write | Keep exit 0 | NO PICK | Already built that way; files are safe |
| D11 | `.81` per-file test selection | Close, won't do | AGREE | Measured twice: 15% gain at best |
| D12 | `.8`, `.9` pilots | Close both, won't do | AGREE | Measured: saves lines, adds a fragile file |
| D13a | `.16` ADR 0004/0029 rewrite | Decide now: reject the rewrite, close `.16` | DISAGREE | A parked decision with a measured answer is debt |
| D13b | gitignored bootstrap-written resources | No | NO PICK | A fresh clone would be broken before bootstrap |
| D13c | agent docs through a verb | No | NO PICK | Files work offline and in every agent tool |
| D14 | settings-base shim | Delete the shim now; no shim release | DISAGREE | A tag pin never breaks; a shim is backward compatibility in code |
| D15 | machine rows and the exit code | Split: fail only when a repo change or apply can fix it | NO PICK | Load and wall time are not the repo's verdict |
| D16a | blueprint files beads itself | No, print only | AGREE | A consumer may have no `bd` and no shelf checkout |
| D16b | `bead` field required on exceptions | Accepted, never required | DISAGREE | Most exceptions are not shelf defects |
| D16c | where metrics live | Nowhere yet | DISAGREE | The loop has run once; metrics would be decoration |
| D16d | which gap runs the loop first | fda-docs-agent's legacy-parts defect, not an ogy gap | DISAGREE | It already travelled 5 of 6 steps for real |
| D17 | apply verify: two clean-clone passes | One pass, on the working tree | DISAGREE | The pass to drop is the first one, not the second |
| D18 | red verification and apply's exit code | Yes: a red gate in the fresh clone makes apply exit 1 | NO PICK | "Applied" must not look like "works" |
| D19 | bare `blueprint` runs the pinned engine | Accept, with the fallback named in the plan | AGREE | It fixed non-convergence; a silent fallback brings it back |
| D20 | `.14` held by a dead session | Reassign and close | AGREE | Fix landed |
| D21 | shelf's clean-clone budget | Re-measure, then record 2x | DISAGREE | The 460 s number predates the queue-wait fix |
| D22 | ~50 stale worktrees | Agent removes merged-and-clean ones now; rule: the merging session removes its own | NO PICK | 38 of 50 are fully merged |
| D23 | ADR 0043 | Accept, with one added sentence | NO PICK | It is your own words; D1 shows one gap |
| D24 | post-merge gate removed | Accept, and amend ADR 0027 | AGREE | The code now contradicts an owner-accepted ADR |
| D25 | Beadbox | Uninstall | AGREE | Still installed |
| D26 | `.129` dead check scripts | Close as a non-goal | NO PICK | One incident, one consumer, already fixed there |
| D27a | `.64` dogfood | Do, on the release candidate | NO PICK | Two machine rows from done |
| D27b | `.11` convergence on the release | Do, first thing after the tag | NO PICK | It is the real proof |
| D27c | `.10` plugin-repo shape | Schedule after `.11` | NO PICK | Second shape, and the only shell evidence |
| D27d | `.115` one command pair | Close after `.11` passes; `relay` stays | NO PICK | Built; open are the proof criterion and `relay`'s fate (D16a) |
| D28 | cut-off and closing the epic | Keep the cut-off; move the 6 research beads out; close when a defined proof passes | DISAGREE | The cut-off was broken twice in one day; "proof passes" is undefined |
| D29 | `.114` session context cost | Drop | NO PICK | Untested levers; `.176` covers it |
| N1 | release blueprint | Fix 3 row defects, then tag 0.44.0 | NEW | 176 commits since the last tag; consumers have none of this work |
| N2 | apply on the real fda-docs-agent | Agent runs it after your yes; you commit | NEW | Every proof ran on scratch clones |
| N3 | 5 in-progress beads nobody holds | Reset 4 to open, park `.107`; agents finish the agent-doable list | NEW | "Agents can do no more" is not true |
| N4 | `.171` marked block in pyproject | Confirm the drop | NEW | 3 owner questions left open in the evidence file |
| N5 | fda expiry wall on 2027-01-31 | Stagger: durable ones later, test debt keeps the date | NEW | All 12 exceptions expire the same day, 42 days out |
| N6 | commit the Run 5 evidence and this file | Yes | NEW | Both exist only in one worktree |
| N7 | owner items outside this epic | Answer separately; not assessed here | NEW | 2 ready-for-human beads, 2 proposed ADRs |

## D1 fda-docs-agent row `layout.service-structure`

CONTEXT
- The row checks that each service keeps its source in `src/` and that no folder holds more than 25 code files.
- It is not about the backend. The backend passes. It fails on 4 files in `frontend/` that sit outside `frontend/src/`:
  - `frontend/.dependency-cruiser.cjs`: the config file of a tool blueprint's own node standard requires.
  - `frontend/build_stamp.py`: the script that fingerprints the frontend build.
  - `frontend/dev/dev-server.mjs`, `frontend/dev/shell-plugin.mjs`: the dev server.
- Why: `_node_layout` exempts file names containing `.config.`, `.d.ts` and tests, and the folders `scripts`, `tools`, `bin`, `config`, `public`, `docs` plus the test folders. A dotfile config such as `.dependency-cruiser.cjs` matches none of these. `dev/` is not on the folder list, and `build_stamp.py` sits loose in the service root.
- Cost if wrong: every node repo with a dependency-cruiser config fails this row forever, or people start moving configs into `src/`.
- The row enforces ADR 0043, which is still `proposed` (D23). Answer D23 first.

OPTIONS
- A. Fix the row: a tool's dotfile config is not source. An agent moves fda's `dev/*` and `build_stamp.py` into `frontend/scripts/`, a folder the row already allows. No new folder name.
- B. Same, but add `dev/` to the allowed folders. A seventh name for the same thing.
- C. Override in fda with an expiry. The false positive stays for the next consumer.
- D. Defer. fda never reaches exit 0.

SELECTED: A.

WHY
- One of four findings is a plain false positive: blueprint flags a file its own standard asks for. Standing rule: fix the row.
- The other three are the row working: loose tooling goes to a folder that already has a name. The list of six allowed names is already wide (ADR 0028, no optionality); do not widen it.
- Cost: one small blueprint change with fixtures; 3 file moves in fda plus path edits in `package.json` and the justfile.
- The standing rule (fix the row, never hand-fix the repo) is about config gaps. Moving three code files is the row's remedy carried out by an agent, like fixing a lint finding. If you read the rule strictly, say so: then the row needs a move fix that apply performs, which is more work for the same result.
- Changes my mind: if the dev server is shipped to users, it is source and belongs in `src/`.

VERDICT: DISAGREE (the question was framed as a backend src/ layout choice; it is a row defect plus 3 file moves).
Answer: `yes` = A.

## D2 fda-docs-agent row `stack.hidden-files`

CONTEXT
- The row lists every exclusion that keeps a file away from the linters and type checkers. Each needs a one-line reason in `.config/hidden-files/allow.toml`, or the exclusion goes.
- It exists because a too-wide exclude once hid 312 production files from the type gate in shelf.
- fda has 9 findings. They are three different things, so three cards.

| # | finding | what it is | card |
|---|---|---|---|
| 1 | ruff excludes `frontend` | hides one real python file, `frontend/build_stamp.py` | D2b |
| 2 | ruff excludes `.dev` | git-ignored dev data, no tracked file | D2a now, D2c later |
| 3 | biome skips `frontend/pnpm-lock.yaml` | a generated lock file | D2c |
| 4 | biome skips `frontend/tests/fixtures` | recorded test data | D2a |
| 5 | biome does not reach `frontend/.dependency-cruiser.cjs` | a tool config | D2c |
| 6 | biome does not reach `frontend/biome.jsonc` | biome's own config | D2c |
| 7 | biome does not reach `frontend/knip.jsonc` | a tool config | D2c |
| 8 | biome does not reach `frontend/dev/*` | the dev server, real code | D2b |
| 9 | biome does not reach `frontend/tests/*` | 9 test suites, two over 590 lines | D2b |

### D2a allow entries

OPTIONS
- A. Two entries:
  ```toml
  [allow]
  "frontend/tests/fixtures" = "recorded fixture data the suites compare against; not source"
  ".dev" = "dev-mode runtime data, git-ignored, holds no tracked file"
  ```
- B. Allow all 9. Makes the row green and the row worthless.
- C. Allow none; close every exclusion. Fixtures would be reformatted by biome and stop matching.

SELECTED: A.
WHY: these two hide data, not code. `allow.toml` is the consumer's own record of your reasons, so an agent writes it after your yes; that is the designed path, not a hand-fix. Everything else is either real code that should be linted (D2b) or something blueprint should never have asked about (D2c). Cost: none. Changes my mind: nothing found.
VERDICT: NO PICK. Answer: `yes` = A.

### D2b close the real holes

OPTIONS
- A. Blueprint gives the row a fix for these two shapes: a tracked code folder inside the service that biome `includes` does not reach is added; a ruff exclude whose only purpose ruff's defaults already serve (`node_modules`) is removed. `apply` then writes it in fda. An agent fixes whatever the linters report in the code afterwards.
- B. Allow them with a reason. 9 test suites stay unlinted.

SELECTED: A.
WHY: this is the row doing its job. `frontend/tests/*` is about 2000 lines of check code no tool reads. Editing fda's biome and ruff config by hand would break the standing rule (a config gap is a blueprint defect), so the change goes through a row fix. Cost: one blueprint change; an unknown number of biome findings in the suites, agent work. Changes my mind: if the suites are replaced by vitest soon (D3 option B), lint the new ones instead.
VERDICT: NEW. Answer: `yes` = A.

### D2c the row asks about things that are not hidden code

OPTIONS
- A. Blueprint defect: the row never lists a lock file, a tool's own config file, or an exclusion that matches no tracked file.
- B. Leave the row; every consumer writes the same 5 allow lines.

SELECTED: A.
WHY: 5 of 9 findings in the first real node consumer are noise. A row that is half noise gets a blanket allow. Cost: one blueprint change with fixtures. After it, drop the `.dev` entry from D2a (the row reports an allow entry that matches nothing hidden).
VERDICT: NEW. Answer: `yes` = A.

## D3 fda-docs-agent row `framework.vite.tests`

CONTEXT
- The row wants the frontend tests to run under vitest (the test runner that shares Vite's build pipeline).
- fda has no vitest. Its frontend tests are 9 hand-written `*_checks.mjs` suites on jsdom, started by `python3 tests/suites.py`.
- fda already carries a waiver for the same gap one layer down: `stack.node.tests` and `stack.node.coverage`, until 2027-01-31, `decided_by = "agent"`. PR 522 turned `framework.vite.tests` into a real check, so the same missing thing now fails a second row the waiver does not cover.
- "Promote the vite standard to evidenced" does not help: promotion only removes the `unproven-standard` prefix and hands the fix to an agent. The row still fails.

OPTIONS
- A. Waive: you confirm the existing node waivers (D7 rows 10, 11) and blueprint is fixed so one missing test runner fails one row, not two. Expiry 2027-01-31.
- B. Port the 9 suites to vitest now. A rewrite; two files are 591 and 679 lines.
- C. Promote the vite profile. Changes the label, not the verdict.
- D. Leave as is. fda never reaches exit 0.

SELECTED: A.

WHY
- The suites work and the gate runs them (Run 5: green).
- Cost: no coverage floor on the frontend until the port. That is real debt with a date on it.
- A jsdom suite reached 130 GB of memory on 2026-12-18; fda wrapped its recipes in a memory guard because of it. If that repeats, port (B): vitest isolates workers.
- Changes my mind: a second incident, or the suites growing past what one person can read.

VERDICT: DISAGREE (promotion is not one of the real options).
Answer: `yes` = A · `B` = port now.

## D4 `mise trust` on the real fda-docs-agent clone

CONTEXT
- mise is the tool that installs pinned versions of node, uv, just and so on. Its config file can also set environment variables and run commands, so mise refuses an unseen config until you trust it. Blueprint never trusts for you.
- Without trust, `just check` and `blueprint apply` stop at once in the real repo.

What to read: `/Users/iorlas/Workspaces/fda-docs-agent/.config/mise.toml`. At HEAD 3ba15e1 it is one `[tools]` table with 10 exact pins (node, pnpm, uv, just, gitleaks, prek, ripgrep, ast-grep, typos, and `bd` from `github:gastownhall/beads`). Safe means:
- No `[env]`, `[tasks]`, `[hooks]`, `[settings]` table and no `{{ exec(...) }}` template.
- No other mise file in the repo root: `mise.toml`, `.mise.toml`, `mise.local.toml`, `.tool-versions`.
- The one unusual line is `bd`: a binary downloaded from a GitHub release of a third-party repo. `.config/mise.lock` pins it.

OPTIONS
- A. Read the file, then `mise trust /Users/iorlas/Workspaces/fda-docs-agent/.config/mise.toml` (the file, not the folder).
- B. Do not trust. Nothing runs in the real repo; the proof stays on scratch clones.

SELECTED: A.
WHY: tool pins only. Cost: you read 12 lines. Read it again whenever the file changes. Changes my mind: any table other than `[tools]`.
VERDICT: AGREE. Answer: `yes` = A.

## D5 Promote the node and shell profiles to "evidenced"

CONTEXT
- A provisional profile hands every red row to you with the prefix `unproven-standard`, because a provisional recipe applied on a blanket yes once broke a consumer's `git clone` and another's compile.
- The rule is written three ways: `python-uv.toml` says "the shelf and a consumer run it"; `node.toml` says "a consumer runs the set red and green through its own gate"; `stack.py` says "evidenced in a second repo". Pick one wording as part of this card.
- Node evidence today: one consumer it was extracted from; a second audited (11 rows passing, red when planted); fda's gate green in Run 5. Gaps: no red seen through fda's own gate; fda waives tests and coverage; 5 of its node steps run through overrides, wrapped in a guard, not as rendered.
- Shell evidence today: one consumer. fda adds none: its `detection` override switches the shell standard off and apply deleted `shell.just`.

OPTIONS
- A. Node: an agent plants one lint error and one type error in a scratch fda clone and shows the gate red, then promote. Shell: stays provisional until `.10` (iorlas-delegate, a shell repo) runs it. Rule wording: "a second repo runs the set red and green through its own gate".
- B. Promote both now. Shell has one consumer; that is the exact case the rule exists for.
- C. Promote neither. Node stays owner-gated for a 30-minute gap.

SELECTED: A.
WHY: node is one cheap run from meeting its own rule; shell is not close. Cost: one agent run. Changes my mind: a second shell consumer passing its gate.
VERDICT: DISAGREE (with promoting both). Answer: `yes` = A.

## D6 Binary-assets standard

CONTEXT
- "Binary assets" = a rule for large binary files (images, fonts, archives) in git. For a Vite frontend the role is already marked not-applicable with a reason: the build hashes small assets; large binaries are the repo's own decision.
- fda-docs-agent tracks 1 binary file and uses no LFS.

OPTIONS
- A. Drop: keep not-applicable, write no standard.
- B. Define one (size cap, LFS rule).

SELECTED: A.
WHY: no consumer has the pain. Protection is earned (constitution). Cost: none. Changes my mind: a repo that bloats from committed binaries.
VERDICT: AGREE. Answer: `yes` = A.

## D7 fda-docs-agent's exceptions

CONTEXT
- This is larger than "waivers". fda has 9 overrides and 3 waivers, every one `decided_by = "agent"`. The audit-only row `layout.exceptions-confirmed` fails on all 12: an exception counts only with your yes.
- Your earlier "ok" was not recorded as a decision, correctly: it named none of them.
- All 12 expire on 2027-01-31, 42 days from now (N5).

| # | exception | reason given | selected |
|---|---|---|---|
| 1 | override `gate.recipe-shadowing`, `frontend::build` | the committed bundle is rebuilt into a temp folder and compared | confirm; replace later by the rendered `build-check` step (declare `build = "backend/ui"` on the module) |
| 2 | override `gate.recipe-shadowing`, `test` | tests run through a memory and time guard after the 130 GB jsdom incident | confirm |
| 3-6 | override `gate.recipe-shadowing`, `frontend::lint`, `::types`, `::deps`, `::arch` | same guard, same reason | refuse: the incident was a test suite; nothing shows biome, tsc, knip or dependency-cruiser needing a cap |
| 7 | override `detection`, `backend/tests` | the `.sh` files there are check scripts, already shellchecked by `just scripts` | confirm |
| 8 | override `hooks.no-tests-at-commit` | | delete: blueprint reports it dead, the row passes without it |
| 9 | override `gate.clean-clone` | the gate is slow and the wait was queueing | refuse: it has no scope, so it also excuses a fresh clone that is broken. Record a real budget instead (`clean-clone-seconds`, 2x the measured own time) |
| 10 | waiver `stack.node.tests` | no vitest, suites kept on purpose | confirm (D3) |
| 11 | waiver `stack.node.coverage` | no vitest, no coverage floor | confirm (follows 10) |
| 12 | waiver `tools.uv-only` | fires only on a git-ignored client folder | delete: blueprint reports it unused |

OPTIONS
- A. As the table: confirm 5 (rows 1, 2, 7, 10, 11), refuse 4 (3-6) and 9, delete 8 and 12.
- B. Confirm all 12. Fast; keeps 4 overrides with no evidence and one that can hide a broken clone.
- C. Confirm none. The gate changes shape under a repo that is green today.

SELECTED: A.

WHY
- `.config/blueprint.toml` exceptions are the consumer's record of your decisions; an agent edits them only to write down what you said here.
- Rows 3-6 copy one reason onto four steps it does not describe. Without them fda runs the rendered recipes, which is also the evidence D5 needs.
- The run guard itself is generic (a memory and wall-clock cap around a recipe). Rendered recipes have none. That is a blueprint gap, not fda's glue to keep: file it for the shelf (ADR 0006).
- Cost: if tsc or biome does blow up on this machine, rows 3-6 come back with evidence.
- Changes my mind on 3-6: a recorded memory number for any of those four steps.

VERDICT: DISAGREE (scope: 12 exceptions, and not all deserve a yes).
Answer: `yes` = A · `B` = confirm all.

## D8 `.46` C5: the plan digest is bound to one clone

CONTEXT
- The digest you approve is a hash of the plan's lines. One of those lines, when shelf pins move, reads `shelf pins to <tag> (migration <id>)` (`status.py:124`). That id is another hash, and it includes each touched file's device and inode numbers (the disk's ids of a file) (`migration.py:90`).
- So whenever the plan moves pins, the digest is bound to one checkout. Worse, it changes when a file gets a new inode with the same content: an editor that saves by replacing the file, a branch switched away and back. You then get "the plan changed since it was read" with nothing changed.
- The ids have one real use: inside a single `apply` run, to notice a file swapped between reading and writing (`upgrade.py:176`). Apply recomputes the plan itself, so that guard does not need the ids to be in the digest you type.

OPTIONS
- A. Do not bind: take the file ids out of the digest; keep them as the in-run swap guard. The digest then means "this content, this plan" in any clone.
- B. Bind on purpose and say so in the output. An approval can never move between worktrees, and spurious "plan changed" stays.
- C. Leave as is, undocumented.

SELECTED: A.
WHY: you approve what will be written, not where the file sits on disk. Cost: a plan read in one clone can be approved in another clone that has the identical plan; that is the same decision. Changes my mind: a case where two clones with identical plan text should not share an approval.
VERDICT: NO PICK. Answer: `yes` = A · `B` = bind.

## D9 `.46` C7: release-impact is hardcoded

CONTEXT
- "Release impact" = which of your runtime packages a pin bump moves. The plan prints "release impact unknown: no packaged release inventory" every time.
- The inventory exists: `.43` is closed (PR 393), `packages/blueprint/src/blueprint/data/release_inventory.json` ships in the package, `impact.py` reads it. Only `plan.py:79` was never connected.

OPTIONS
- A. Not an owner decision: an agent connects `impact.py` to the plan, or deletes the line if it cannot say something true.
- B. Accept the hardcode. A line that always says "unknown" is noise.
- C. Wait. For nothing: the blocker is gone.

SELECTED: A.
WHY: the stated blocker no longer exists. Cost: small agent task inside an existing bead. Changes my mind: nothing.
VERDICT: DISAGREE (not yours to decide). Answer: `yes` = A.

## D10 `.56` item 7: exit code when the report cannot be printed after the files are written

CONTEXT
- Item 7 reads "exit/report contract when close fails after durable publication". Plainly: apply has written every file safely, then printing the report fails (closed terminal, broken pipe). What exit code?
- Main already answers: success stays success (`upgrade.py:366`), with a one-line note on stderr if stderr still works.

OPTIONS
- A. Ratify: exit 0. The caller reruns bare `blueprint` (it writes nothing) to see the state.
- B. A separate exit code for "written, report lost". One more code every caller must learn, for a case nobody has hit.

SELECTED: A.
WHY: files are the truth; the report can be reprinted. Cost: a script reading the pipe sees nothing once. Changes my mind: an automation that needs the report in the same call.
VERDICT: NO PICK. Answer: `yes` = A.

## D11 `.81` per-file test selection

CONTEXT
- Idea: on a change, run only the test files that touch the changed module, so a blueprint change does not cost 300 to 450 s.
- Measured twice. Import graph: a median module is reached by 124 of 126 test files. Coverage map (testmon): one edited function reran 53% of tests, 15% less wall time, at the price of a new dependency, a per-worktree database and a new way to skip a test silently.

OPTIONS
- A. Close as won't do.
- B. Adopt testmon for 15%.

SELECTED: A.
WHY: 53 of the last 60 blueprint commits touch shared modules, so 15% is the ceiling. The time is elsewhere: `test_apply_plan.py` alone is 225 to 360 CPU seconds (`evidence/gate-time.md`, cut 6), and the queue behind other sessions. Cost: none. Changes my mind: blueprint split into packages whose tests do not all load the runner.
VERDICT: AGREE. Answer: `yes` = A.

## D12 `.8` and `.9` pilots (shared ruff base, thin justfile)

CONTEXT
- Idea: a consumer inherits lint config and gate recipes from the blueprint package instead of carrying copies.
- Measured (`evidence/pilots-shared-base.md`): the ruff base saves about 92 lines and removes no file; the justfile saves 3 files, 259 lines. Both need a file path, and every way to provide one is worse than the copy: a tracked copy is the copy model again; a path into `.venv` carries the Python version and fails before `uv sync`; a git-ignored generated file leaves a fresh clone broken until bootstrap.

OPTIONS
- A. Close both as won't do. Keep the one thing that shipped: blueprint now judges ruff rules through the `extend` chain.
- B. Keep open behind `.16`.

SELECTED: A.
WHY: measured, verdict drop. Cost, said plainly: the epic's second headline, "far fewer files per consumer", is not delivered by this route. `.175` (minimum scripts and files) is where it continues. Changes my mind: ruff or just learning to import from a package.
VERDICT: AGREE. Answer: `yes` = A.

## D13 `.16` ADR 0004/0029 rewrite, and two sub-decisions

CONTEXT
- ADR 0004: consumers copy and own the lint config. ADR 0029: the justfile imports files blueprint renders into the repo. `.16` proposes replacing both with resources served from the blueprint package.
- It is parked at P4 "ready for human". The pilots it would unblock are measured and dropped (D12).

### D13a the rewrite itself

OPTIONS
- A. Decide now: reject the rewrite, keep copy-and-render, close `.16`. Record the pilot numbers in the History of ADR 0004 and 0029.
- B. Leave parked.
- C. Accept the rewrite.

SELECTED: A.
WHY: a parked owner decision whose evidence is already in is debt that every roadmap read pays for. The render model has a drift check (`render --check`); the cost of copies is lines, not errors. Cost: closes the door until new evidence. Changes my mind: `.175` finding a mechanism that works before bootstrap.
VERDICT: DISAGREE (with leaving it parked). Answer: `yes` = A.

### D13b may a consumer depend on a git-ignored file that bootstrap writes

OPTIONS
- A. No.
- B. Yes, for the ruff base and the `.just` files.

SELECTED: A.
WHY: a fresh clone would show lint errors in the editor and `just` would not even parse until bootstrap ran; blueprint's own `gate.one-command` row reads the justfile and would fail too. Cost: the copies stay. Changes my mind: nothing measured so far.
VERDICT: NO PICK. Answer: `yes` = A.

### D13c agent docs served by a command instead of files

OPTIONS
- A. No: `docs/agents/*.md` stay rendered files.
- B. Yes: `blueprint docs <name>`, AGENTS.md links a command.

SELECTED: A.
WHY: files work offline, before install, and in every agent tool (Claude Code, Codex, opencode). They are rendered from one source and drift is checked. Saving: about 10 files, 345 lines per repo. Cost: those lines. Changes my mind: `.176` (token waste) showing agents read these files whole when a command could answer in a few lines.
VERDICT: NO PICK. Answer: `yes` = A.

## D14 `.105` settings-base shim

CONTEXT
- settings-base was merged into `layered_config.env` (PR 523). settings-base remains as a shim because ogy imports it.
- ogy pins settings-base by git tag. Tags are never deleted, so ogy's current pin works forever, shim or no shim. The shim only matters the day ogy bumps its pins.
- Blueprint's upgrade already carries a rename-and-removal map (`shelf_sources.renamed()`), built for exactly this: it caught ogy's removed `argparse-mcp` before locking.
- Inside shelf nothing but the shim package itself imports `settings_base` (checked on main: the only other mentions are the workspace list in the root `pyproject.toml` and one file in blueprint).
- Side facts: `use-cases/a2web--settings-base.toml` is `retired`; layered-config's only use-case file is task-loop, which is deprecated. With no active use-case, the reconcile pass would call layered-config orphaned.

OPTIONS
- A. Delete the shim now, release nothing for it. Add `settings-base -> layered-config` to the rename map. Move ogy's use-case file to layered-config. ogy changes its import when it next upgrades.
- B. Release the shim once, delete it when ogy moves. Rule: "a shim lives until its last consumer's next pin bump".
- C. Keep the shim with no date.

SELECTED: A. Timing rule: a shim never ships; the rename goes into the rename map in the same change that moves the code.

WHY
- ADR 0028: no backward compatibility in code. Constitution: remove, never deprecate.
- ogy is assess-only in this epic; nobody is scheduled to bump it.
- Cost: ogy's next upgrade includes an import edit (`settings_base` to `layered_config.env`), named by the plan.
- Changes my mind: ogy needing a new settings-base feature before it can move.

VERDICT: DISAGREE (you asked when to release the shim; the answer is never). Answer: `yes` = A · `B` = release once.

## D15 `.71`: does a machine-dependent row fail the exit code

CONTEXT
- Five rows depend on the machine, not the repo: `gate.clean-clone`, `stack.tools-installed`, `stack.python-installed`, `stack.python-uv.uv-tool`, `stack.pytest-temp-base`. All are audit-only.
- Since PR 538 they are counted apart in the summary line. The exit code still treats them like any row: one failing gives exit 1 (`runner.py:73`).
- `gate.clean-clone` is two questions in one row: does a fresh clone pass the gate (a fact about the repo), and how long did it take (a fact about the box and its load).

OPTIONS
- A. Split by who can fix it. Exit 1 only when a repo change or `blueprint apply` fixes it: a fresh clone that fails the gate, a missing tool. Notice only, exit unchanged: over budget, load, temp folder size, other sessions' worktrees (D22).
- B. All machine rows informational. A broken fresh clone would then exit 0.
- C. Keep as today. Green depends on what else the machine is doing.

SELECTED: A.
WHY: an exit code should mean the same thing on a quiet box and a loaded one. But "a new clone cannot run the gate" is the most important row blueprint has and must stay red. Cost: the clean-clone row needs its two halves separated. Changes my mind: nothing.
VERDICT: NO PICK. Answer: `yes` = A · `B` = all informational.

## D16 `.12` feedback loop

CONTEXT
- The loop: a consumer hits friction, it becomes a shelf bead, the fix is released, the consumer retries and its exception is removed. Built so far: `blueprint relay --row ID` prints bead text. Design: `feedback-loop.md`.

### D16a does blueprint file beads itself

OPTIONS: A. No, print only; a shelf session files. B. Yes, blueprint calls `bd`.
SELECTED: A.
WHY: a consumer repo may have no `bd` and no shelf checkout, and a tool that never commits should not write into another repo's tracker. Cost: one paste. Changes my mind: more than a handful of relays a week.
VERDICT: AGREE. Answer: `yes` = A.

### D16b is a `bead` field required on exceptions

OPTIONS: A. Accepted, never required; a row says "this exception names a closed bead, delete it". B. Warn now, fail one release later (the design's pick). C. No field.
SELECTED: A.
WHY: most exceptions are a repo's own durable choice, not a shelf defect (fda's `detection` override has no bead to name). Requiring it produces invented bead ids. Cost: an exception for a shelf defect can forget its bead. Changes my mind: exceptions outliving their fix because nobody linked them.
VERDICT: DISAGREE (with the design's B). Answer: `yes` = A.

### D16c where metrics live

OPTIONS: A. Nowhere yet; revisit after 5 loops. B. Derived from bead dates, tag dates and exception dates, reported by `tools/blueprint_fitness` (the design's pick). C. A new store.
SELECTED: A.
WHY: one owner, three consumers, one completed loop. Time-to-fix numbers on that sample are decoration, and B is still code to write and keep. Cost: none now. Changes my mind: a second owner or a tenth consumer.
VERDICT: DISAGREE (with B). Answer: `yes` = A.

### D16d which gap runs the loop first

OPTIONS
- A. Change the acceptance of `.12` from "one ogy gap" to the gap that already ran: fda-docs-agent's legacy-parts defect (Run 1 defect 1: old rendered files blocked every apply). It went report, bead, test, fix. Missing: the release (N1) and the retry on the real repo (N2).
- B. Pick an ogy gap and stage the loop in a scratch clone.

SELECTED: A.
WHY: ogy is assess-only and never adopted; a staged loop on it proves the staging. The fda gap is real and four fifths done. Cost: none beyond N1 and N2. Changes my mind: ogy becoming a real consumer.
VERDICT: DISAGREE (with ogy). Answer: `yes` = A.

## D17 `.167`: apply's verify runs two clean-clone passes

CONTEXT
- At its end, apply checks the result in a fresh clone. Pass 1 clones the last commit (HEAD). Pass 2 runs on a snapshot of the working tree, only if pass 1 fails and files are uncommitted. Each is about 250 s on fda; verify was 541 s of a 636 s apply.
- Apply never commits. So pass 1 tests the tree from before apply. The tree apply produced is only ever seen by pass 2.
- In Run 5 both passes report "check: pass" (256 s, 253 s). Pass 2 only starts when pass 1 is judged failing, and the code judges an over-budget run failing (`gate_clone.py:184`); fda's budget is 120 s. So the reading that fits is: pass 2 was triggered by time, not by a red gate. Read from code and the run log, not reproduced. An over-budget pass is not a broken tree.

OPTIONS
- A. In apply: one pass, on the working tree. In `--audit`: HEAD first, second pass only when the gate itself is red, never for being over budget.
- B. Keep both passes (your pick).
- C. Skip the second pass. Saves 250 s and stops checking what apply wrote.

SELECTED: A.
WHY: the choice offered was "skip the second or keep both"; the useless one inside apply is the first. A saves the same 250 s and keeps the check that matters. Cost: apply no longer says whether the repo was green before it started; bare `blueprint --audit` still does. Changes my mind: a case where apply's result is only valid relative to HEAD's result.
VERDICT: DISAGREE. Answer: `yes` = A · `B` = keep both.

## D18 `.165`: a red verification and apply's exit code

CONTEXT
- Today (`apply_write.py:82`): the verification's red rows are "the report, not a failure". Apply's exit comes from the write stages and then the bare report. So apply exits 1 when ordinary rows still fail (Run 5: 3 owner rows), but a red fresh-clone gate, being audit-only, changes nothing.
- A refusal or a rolled-back apply exits 2. So the codes are already distinct; the gap is only that a red fresh-clone gate is invisible to the exit code.

OPTIONS
- A. Yes: if the fresh clone's `just check` is red after apply, apply exits 1 and its last line says so. Over budget alone does not (D15). Last line always one of: "applied, nothing left", "applied, N rows left", "nothing written".
- B. No: keep verification as a report only.
- C. A new exit code for "applied but the gate is red". One more code to learn; 1 already means "something still fails".

SELECTED: A.
WHY: "apply succeeded" must never be readable as "the repo works" when the gate in a fresh clone is red. Cost: an apply that wrote correctly can exit 1 because of a fault that was there before; the last line names it. Changes my mind: nothing.
VERDICT: NO PICK. Answer: `yes` = A.

## D19 `.164`: bare `blueprint` runs the repo's pinned engine

CONTEXT
- To judge the rendered files the way the repo's own gate will, bare `blueprint` now runs `uv run --frozen blueprint gate render --check` inside the consumer. This fixed Run 3, where the plan never emptied because two engine versions disagreed.
- Side effects: `uv run` may create or sync `.venv` and may use the network. `--frozen` means the lock file is never changed. No tracked file is touched. If the pinned engine cannot answer, blueprint falls back to the running engine and says so on stderr.

OPTIONS
- A. Accept, with two conditions: the fallback is named in the plan itself (the `State:` line), not only on stderr; the help text says "writes no tracked file; may sync .venv".
- B. Accept as is.
- C. Reject: never touch the consumer's environment; say "pinned engine unavailable, run `uv sync`".

SELECTED: A.
WHY: the engine that renders must be the engine that judges. A fallback seen only on stderr brings back the exact Run 3 failure with no visible cause. Cost: the first bare run in a fresh clone is slower and needs the network. Changes my mind: a consumer where a `.venv` sync is expensive or unwanted, then C.
VERDICT: AGREE (with conditions). Answer: `yes` = A · `B` = as is.

## D20 `.14` held open by a dead session

CONTEXT: the clean-clone timeout is now reported with its limit (PR 538). The bead stays open only because it is assigned to `tl-f5450700`, a session that no longer exists.
OPTIONS: A. Reassign and close. B. Keep until a second timed run on a2kay and ogy.
SELECTED: A.
WHY: the "hang" was an unreported long stage; that is fixed. A new hang gets a new bead. Cost: none.
VERDICT: AGREE. Answer: `yes` = A.

## D21 shelf's own clean-clone budget

CONTEXT
- Shelf's audit took 460 s and fails `clean-clone-seconds = 240`. That run was at 06:59 UTC on 2026-12-19; the change that subtracts time spent queueing behind other sessions landed at 08:28 UTC. So 460 s likely includes queue time.
- The comment beside the setting says "measured at 19 s (2026-10-10)". It is stale by a factor of ten or more.

OPTIONS
- A. Re-measure on main; record 2x the gate's own time (the row suggests this itself) and fix the comment. Speeding the gate stays in `.152`.
- B. Raise the number now, unmeasured.
- C. Build load-awareness. Queue wait is already excluded; more is over-engineering.

SELECTED: A.
WHY: never set a budget from a number known to be polluted. With D15 an over-budget run becomes a notice anyway. Cost: one audit run. Changes my mind: the re-measure still far over, then the gate speed is the problem.
VERDICT: DISAGREE (with choosing among three before measuring). Answer: `yes` = A.

## D22 `agents.other-worktrees` and ~50 worktrees

CONTEXT
- A worktree is a second checkout of the repo in its own folder; each agent session works in one. This repo has 50 with a branch. For 38 the branch tip is already contained in `origin/main`.
- That count is an upper bound for "safe": it includes a worktree whose branch never got a commit, which is what a live session looks like at its start (the worktree this file was written in is one). And a branch merged by squash looks unmerged, so some of the other 12 may be done too.
- The rule exists and is not followed: ADR 0009 counts "worktree removed" as part of finishing; ADR 0019 allows none more than a day out of step.

OPTIONS
- A. An agent removes every worktree that is merged, clean (no uncommitted or untracked file) and not live (no session attached, nothing touched for a day) now, and lists the rest for you. Rule: the session that merges removes its worktree. The row moves to the machine set (D15): a notice, not a failure of the repo.
- B. You clean by hand.
- C. Blueprint removes merged-and-clean worktrees as an apply fix.

SELECTED: A.
WHY: merged, clean and idle means nothing can be lost. C makes a repo tool delete other sessions' folders, including ones the Claude desktop app manages under `.claude/worktrees/`; too much for a row. Cost: one sweep. Changes my mind: nothing.
VERDICT: NO PICK. Answer: `yes` = A.

## D23 ADR 0043 (proposed, written by an agent)

CONTEXT
- Content: a repo is one service at its root or several services each at a path; each is judged on its own; source in `src/`, tests beside it; at most 25 code files per folder; a file warns at 500 lines and fails at 800.
- Every rule in it is a verbatim quote of your answers on `.74` (2026-12-18). The rows `layout.stacks-in-own-folders` and `layout.service-structure` already enforce it while it is only proposed.
- D1 shows one gap in the wording: "node: source under `src/`" does not say what is not source.

OPTIONS
- A. Accept, with one added sentence saying what is not source: "A tool's config file, and non-shipped tooling in the folders the row names (`scripts/` first), sit beside `src/`."
- B. Accept as written. D1's false positive stays lawful.
- C. Reject, or leave proposed. Two rows keep enforcing a decision that is not in force.

SELECTED: A.
WHY: it is your decision already; only the status is missing. The row carries a folder list the ADR never mentions; the ADR should say it. Cost: none. Changes my mind: if you answer D1 with B (allow `dev/` too), the sentence names it.
VERDICT: NO PICK. Answer: `accept` = A.

## D24 the post-merge gate is gone

CONTEXT
- Before PR 535 a git hook ran `just check` after every merge or pull. Now a green gate records its tree and no later run repeats it; nothing runs on a merge. The gate at push is the only gate.
- ADR 0027 (accepted, decided by you) still says: "a post-merge hook runs the same gate on a merged tree" and lists it under what enforces the ADR. Code and ADR disagree.
- The hole: two branches each green, merged on GitHub with the merge button, give a tree on main that no gate ever saw. The next session to push from it pays the full gate and gets blamed for a failure it did not cause.

OPTIONS
- A. Accept the removal; amend ADR 0027; working rule: merges into main go through a local integration branch that is pushed (so gated), as the `integ/batch-N` branches already do.
- B. Restore the hook. Every pull of an already-gated tree costs minutes again.
- C. Accept and leave the ADR as is.

SELECTED: A.
WHY: one gate per tree is right; a gate after the fact could never undo a merge anyway. But an owner-accepted ADR must not be contradicted silently. Cost: main can be red for the time between a GitHub-side merge and the next push. Changes my mind: main found red twice with nobody noticing.
VERDICT: AGREE (plus the ADR amendment). Answer: `yes` = A.

## D25 Beadbox

CONTEXT: a macOS app for viewing beads; you disliked it. It is still installed (cask `beadbox`, `/Applications/Beadbox.app`).
OPTIONS: A. `brew uninstall --cask beadbox`. B. Keep.
SELECTED: A. WHY: nothing uses it. Cost: none.
VERDICT: AGREE. Answer: `yes` = A.

## D26 `.129`: a check script no gate runs

CONTEXT
- In fda a Playwright check (`backend/tests/ledger_gate.py`) was in no gate and failed unnoticed. Question: should blueprint find such scripts.
- It cannot know a file is "meant to be a check" without a name pattern (false positives: `helpers.py`, `fake_confluence.py`) or a declared list (which a forgotten script is not on either).
- fda has since put its ledger and screenshot checks into `check-extra` (Run 4 shows them running).

OPTIONS
- A. Non-goal for now: close `.129` with a note; the rule in words is "a check is a test the stack's runner collects". Reopen on a second incident.
- B. A row by name pattern (`*_check.py`, `*_gate.py`, `*_checks.mjs`) against the gate's declared step inputs.
- C. A declared check list per module.

SELECTED: A.
WHY: one incident in one consumer, already fixed there. Protection is earned. The root in fda is hand-written test runners; that is D3's debt, not a missing row. Cost: the next forgotten script is also found by a person. Changes my mind: a second repo with the same miss.
VERDICT: NO PICK. Answer: `yes` = A · `B` = build the row.

## D27 real-repo steps

Order that follows from N1: release candidate, `.64`, tag, `.11`, `.10`.

### D27a `.64` dogfood: shelf passes every checkpoint on itself
OPTIONS: A. Do, on the release candidate, before the tag. B. Later. C. Drop.
SELECTED: A.
WHY: the 2026-12-19 run had 98 pass, 2 fail, both machine rows (D21, D22). It is one sweep and one measurement from done, and it is the cheapest test of a release.
VERDICT: NO PICK. Answer: `yes` = A.

### D27b `.11` convergence run on the released artifact
OPTIONS: A. Do first after the tag: real fda-docs-agent (N2), then a2kay. B. Schedule later. C. Drop.
SELECTED: A.
WHY: every proof run so far used main's unreleased engine against a repo pinned to v0.43.13. Nobody has seen what a consumer gets from a tag.
VERDICT: NO PICK. Answer: `yes` = A.

### D27c `.10` qualify the plugin-repo shape (iorlas-delegate)
OPTIONS: A. Schedule after `.11`. B. Now. C. Drop.
SELECTED: A.
WHY: it is the second repo shape and the only source of shell evidence (D5). It also needs `gate.no-ci`, your row: deleting delegate's `.github/workflows/test.yml`. It should not run before the engine is proven on the simpler case.
VERDICT: NO PICK. Answer: `yes` = A.

### D27d `.115` one adaptive command pair
OPTIONS: A. Close when `.11` passes. B. Do more design.
SELECTED: A.
WHY: the pair is built: bare `blueprint` reads, `apply --approve` writes. Two criteria are open. "A repo pinned several versions back ends compliant after one run" is `.11`. "The retired verbs are gone" still has `relay`, which `cli-design.md` keeps until `.12` decides; with D16a (print only) `relay` is the intake and stays, so the criterion is amended, not met.
VERDICT: NO PICK. Answer: `yes` = A.

## D28 the cut-off, and closing the epic

CONTEXT
- 2026-12-19: "once the `.5` proof passes on one real repo, no new beads, only defects the proof finds".
- Since then: `.171` added as an exception (and dropped), then `.173` to `.178` added as a second exception: six research and design beads, the kind the cut-off was written to stop.
- "The proof passes" has no definition. `.5` is closed, yet the proof file's own last line is "not compliant until 3 owner rows are settled", on a scratch clone, with an unreleased engine.
- The epic has 30 open beads.

OPTIONS
- A. Keep the cut-off and make it checkable. Proof passes = the released tag, applied to the real fda-docs-agent: bare `blueprint` exits 0, `just check` green, a second apply writes nothing. Move `.173` to `.178` to a new epic now. Close shelf-nbmm when the proof passes; what is still open then moves to the backlog outside it.
- B. Close the epic today. The headline is unproven on a release.
- C. Drop the cut-off. The epic never ends; it grew by 7 beads the day after you cut it off.

SELECTED: A.
WHY: nothing I found should break the cut-off; what breaks it is that it cannot be tested. An epic with a testable end and three steps left (N1, N2, D27b) is close to done. Cost: one new epic to hold the research. Changes my mind: the release failing on the real repo in a way that needs design, not a fix.
VERDICT: DISAGREE (the cut-off as written is already not holding). Answer: `yes` = A.

## D29 `.114` standing session context cost

CONTEXT: idea: blueprint renders the list of enabled Claude plugins into `.claude/settings.json` and fails on drift, to cut what every session loads. The bead itself says the levers are untested and desktop connectors cannot be controlled from the repo.
OPTIONS: A. Drop: close as covered by `.176` (token waste research). B. Do. C. Keep parked.
SELECTED: A.
WHY: a row for a setting whose effect nobody measured is protection on a guess. `.176` measures first. Cost: none. Changes my mind: `.176` showing plugin sets are the large cost and a project setting cuts it.
VERDICT: NO PICK. Answer: `yes` = A.

## D30 decisions you did not list

### N1 release blueprint

CONTEXT
- The newest tag is `blueprint-v0.43.13`; `packages/blueprint/pyproject.toml` on main still says 0.43.13. 176 commits touch `packages/blueprint` since that tag: the transaction apply, legacy-part reconcile, pinned-engine render, receipts, the new rows.
- Consumers pin by tag, so no consumer has any of it. The pinned-engine rule (D19) means fda's own gate renders with v0.43.13 until its pin moves.
- The runbook needs `just check-all`, `corpus_diff` and `consumer_smoke` before a tag.

OPTIONS
- A. Fix the three row defects that keep fda from exit 0 (D1, D2c, D3's duplicate row), then cut 0.44.0 by the runbook, with `.64` on the candidate.
- B. Tag main now, fix in 0.44.1. The first release then fails its own proof repo.
- C. Keep working on main. The gap grows; every proof stays a proof of something nobody can install.

SELECTED: A.
WHY: this is the largest thing missing from your list. A multi-week run that is not released has delivered nothing to a consumer. Cost: one release cycle. Changes my mind: nothing.
VERDICT: NEW. Answer: `yes` = A.

### N2 apply on the real fda-docs-agent

CONTEXT
- All five runs were scratch clones. The real tree was dirty on 2026-12-18 (1 staged file, 3 untracked folders). Apply refuses to overwrite uncommitted files it owns, and it never commits.
- In the clone `backlog.sync-remote` fails (no Dolt remote for the bead database); that may be a clone artifact. Check it in the real repo.

OPTIONS
- A. After N1 and D4: you commit or clear the dirty files; an agent runs bare `blueprint` and `apply --approve` in the real repo on your yes to the printed digest; you read the diff and commit.
- B. You run it yourself.
- C. Stay on scratch clones.

SELECTED: A.
WHY: the approval step is the digest, which is yours either way; the typing need not be. Cost: about 10 minutes of apply plus your review. Changes my mind: nothing.
VERDICT: NEW. Answer: `yes` = A.

### N3 in-progress beads nobody holds, and work agents can still do

CONTEXT
- `.6`, `.105`, `.106`, `.107`, `.113` are `in_progress` with no assignee since 2026-12-18.
- "Agents can do no more alone" does not hold. Agent-doable today, no owner input needed: `.113` re-triage of five older beads; `.46` C7 (D9); `.56` item 6; `.152` cuts 5, 6, 7 (cut 6, a hermetic `test_apply_plan.py`, is the largest single gate cost, 100 to 150 CPU seconds); `.61` remaining scan tests; `.60` remaining file shapes; the D17 over-budget defect; fda's `hooks.entry-is-the-recipe` row (still failing in the clone, fixed in PR 545, needs a re-apply).

OPTIONS
- A. Reset `.6`, `.105`, `.106`, `.113` to open; agents work the list above while you answer the rest. Each is inside an existing bead, so the cut-off holds. `.107` is not reset: its allow-list part landed and Run 5 applied it (`agents.read-only-allowlist`); what is left is the tool manifest with deny rules, which is the permission layer you parked. Close `.107` on the landed part.
- B. Leave them until the release.

SELECTED: A.
WHY: a bead marked in progress with no holder is invisible to `bd ready`. Cost: none. Changes my mind: nothing.
VERDICT: NEW. Answer: `yes` = A.

### N4 `.171` a marked block in a consumer's `pyproject.toml`

CONTEXT
- Idea: blueprint generates the standard `[tool.*]` tables inside a marked block of the consumer's `pyproject.toml`. Measured: 85 lines cut. The commit calls it dropped, but `evidence/pyproject-generation.md` still ends with three open owner questions (adopt the marker convention, register the row, is 85 lines enough).

OPTIONS
- A. Confirm the drop: no marker convention. The mechanism (`pyproject_block.py`) is not on main; its branch `feat/generate-pyproject-tool-sections` is deleted, not kept for later.
- B. Adopt the convention.

SELECTED: A.
WHY: a new marker convention inside a file people edit, for 85 lines. Same shape and same answer as D12. An unmerged branch kept "for later" is a worktree that never closes (D22). Cost: the lines stay. Changes my mind: drift in those tables causing a real miss.
VERDICT: NEW. Answer: `yes` = A.

### N5 fda's exceptions all expire on 2027-01-31

CONTEXT: whatever you confirm in D7 expires in 42 days. On that date every confirmed exception fails again in one go.
OPTIONS: A. Keep the date: it forces the vitest question (D3) by the end of January. B. Stagger: structural ones (rows 1, 7) to a named ADR or a later date, test debt (2, 10, 11) keeps 2027-01-31.
SELECTED: B.
WHY: rows 1 and 7 are durable shape, not debt; expiring them only makes noise. The test debt should keep a near date. Cost: two edits. Changes my mind: nothing.
VERDICT: NEW. Answer: `yes` = B.

### N6 commit the Run 5 evidence and this file

CONTEXT: the Run 5 section of `evidence/proof-fda-docs-agent.md` is an uncommitted edit in one worktree, and this file is untracked there. A reboot or a worktree sweep (D22) loses both. Committing needs your yes.
OPTIONS: A. Commit both on a docs branch and open a PR. B. Leave uncommitted.
SELECTED: A.
WHY: Run 5 is the only record that apply plus gate went green and idempotent. Cost: one docs PR.
VERDICT: NEW. Answer: `yes` = A.

### N7 owner items outside this epic

CONTEXT: found while reading, not assessed here: beads `shelf-dq9j.2` and `shelf-dq9j.11` carry the ready-for-human label; ADR 0032 (local service package) and ADR 0040 (GraphQL surface) are still `proposed`. There are about 160 open beads outside shelf-nbmm.
OPTIONS: A. Answer them in a separate pass with their own cards. B. Fold them into this pass.
SELECTED: A.
WHY: different subject (the verbs and GraphQL work), different evidence; mixing them in would slow this pass. Cost: a second, smaller pass.
VERDICT: NEW. Answer: `yes` = A.
