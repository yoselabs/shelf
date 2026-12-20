# Workflow reassessment: blueprint end to end, agents first (shelf-nbmm.173)

Written 2026-12-20. Research only: no code changed, no bead filed; every bead below marked NEW is a proposal for the owner.
Umbrella over `clean-room.md` (.174), `consumer-scripts.md` (.175), `token-waste.md` (.176). Those three are not on main yet; they were read from the
`research-batch-1` worktree and are cited as CR, CS, TW with their section or row. Proof runs: `proof-fda-docs-agent.md` (PF).

## 0. Sources, limits, rules of the numbers

- Every number is lifted from CR, CS, TW, PF, `gate-time.md` (GT) or measured here from `--help`. Anything else says `not measured`.
- PF on main holds four tables: first run (undated), re-run 2026-12-19, run 3, run 4. A fifth proof clone (`proof5-a`) is cited by TW and CS but has no table
  on main; no number from it is used except TW's and CS's own.
- Seconds differ by run, engine version and box load (GT: wall moved 2 to 4x between runs); ranges are shown, not averaged.
- Tokens = bytes / 4 (TW's rule). Not a tokenizer count.
- Measured here: `blueprint --help` lists `apply, classify, relay, gate`; `blueprint check` and `blueprint init` both exit with `invalid choice` (argparse).
- Not covered by any of the four docs: pre-commit hook seconds, pre-push seconds when no receipt exists, PR and merge seconds, release step seconds,
  stdout size of `apply`. Marked `not measured` below.
- Actors: agent, human (the owner), hook (git or harness runs it).

## 1. Path tables

### 1.1 Onboard a repo (plan, apply, first green gate)

`init` no longer exists (`--help`); the path is bare `blueprint`, then `apply --approve DIGEST` (`docs/consuming-the-shelf.md` first paragraph). The older
`docs/runbooks/onboard-a-consumer.md:19` still says `uv run blueprint init` (finding F4).

| # | step | command | actor | output | seconds | what can go wrong | gap: no owner / no message naming the fix |
|---|---|---|---|---|---|---|---|
| 1 | get mise on the machine | none documented | human | n/a | `mise install --locked` itself 7 to 8 s (CR 2.1, 4 homes) | `sh: mise: command not found`; after install `just`, `uv`, `bd` still `command not found` until the shims dir is on PATH (CR 3.1) | **No owner.** No file says how to get mise or how to put shims on PATH; named only inside an audit row (`tool_pins.py:295-298`, CR 1.2) |
| 2 | trust the mise config | `mise trust --yes <clone>/.config/mise.toml` | human (owner's yes) | one-line diagnosis, exit 3 (PF run 4: names `.config/mise.toml`, fixed since run 3) | 0 | bare `blueprint` inside an untrusted clone dies with a raw `mise ERROR` before blueprint starts (PF first run step 0, re-run step 0; `trust-first` launcher fixes it for the skill only) | Message fine. Policy contradicted: on mise 2026.12.4 `mise install` trusts a code-free config anyway (CR 3.3, 3 homes). Untested for `[env]`/templates |
| 3 | plan | `sh trust-first uv run blueprint --repo .` | agent | 1,861 B out + 510 B err (TW, ~590 tok) | 10 s plan + 33 s audit = 44 s (PF run 4); 37 s (re-run); 96 s (run 3); 17 s (TW, other clone) | text hides digest when rows blocked (fixed, PF re-run step 1); exit 1 by design | none |
| 4 | owner decisions | numbered question round; `[[profile.classified]]` writes | human + agent | 3 owner rows each run (`layout.service-structure`, `stack.hidden-files`, `framework.vite.tests`) | not measured | `unproven-standard` rows have no standard to apply (`framework.vite.*`, bead .113 in progress) | an owner row has no deadline or default recorded outside chat |
| 5 | apply | `blueprint apply --approve DIGEST` | agent | stdout size not measured; writes 11 files + 1 new (run 4) | **636 s** (run 4: verify 544 s, which ran the clean-clone `just check` twice, 260 + 252 s); 1,379 s (run 3); ~1,080 s (re-run) | refused on legacy parts (fixed .141/.158); `uv lock` failure now restores every file (run 3 step 6, run 4 step 6: tree hash identical) | the double verify has no bead (PF run 4 defect 1); the tool timeout is 120 s, so the agent polls |
| 6 | re-run plan | bare `blueprint` | agent | not measured | 10 s (run 4: converged) | not empty before run 4 (version skew; fixed .162/.164) | still 2 agent rows (`gate.recipe-calls`, `hooks.entry-is-the-recipe`) + 3 owner rows after every apply (PF re-run step 3, run 3, run 4); exit stays 1 |
| 7 | apply again | same | agent | "nothing to write" | 10 s | refuses with "uncommitted changes in files it would overwrite" if re-run on a half-landed tree (run 3 step 4: 56 s, zero files changed) | the refusal shows only at apply, not in the plan (TW row 10) |
| 8 | bootstrap the tools | `just tools` or `sh .config/blueprint/workspace-init` | agent / hook | mise prints 10 "already installed" lines (TW: 1,743 B err) | `just tools` 6 s; `bd bootstrap` 5 s (CR 2.1); workspace-init 6.6 s warm (TW) | `just: command not found` first (CR 2.1 steps 0, 2); `bd bootstrap` against a missing origin exits 0 with an empty tracker (CR 3.4) | warning exists only in `workspace-init`, absent from a consumer pinned at 0.43.10 (CR 3.4) |
| 9 | first `just check` | `just check` bare, background | agent | green: ~40 B; red: ~200 B plus a 7 to 37 KB log read (TW) | run 4: 241 s incl. `check-extra`, `backend:test` 89 s over a 60 s budget; run 3: 138 s gate + `check-extra`; clean room cold: 85 s, **3 red** | shellcheck unpinned in the consumer: three unrelated reds (CR 2.1); `beads-lint` red before any step on an unbootstrapped clone (PF first run step 5: 47 s) | "run `just tools`" does not install what is not pinned (CR 3.2): a false fix |
| 10 | survey + relay | copy `survey.toml` to `docs/blueprint/survey.md`, `blueprint relay` | agent | 3,319 B read + ~3,319 B written (TW) | not measured | the copy is a consumer file no footprint count includes (CS counts none for `docs/blueprint/`) | none |

Cold start to first red/green verdict, clean room: 7 + 6 + 5 + 85 = ~110 s of tool time (CR 2.1), with 3 reds on a repo that is green on the owner's machine.
Onboard of an existing consumer (fda, run 4): 44 + 636 + 10 + 10 + 241 = ~940 s of tool time, none of it the owner's.

### 1.2 Daily work (edit, gate, fix, commit, push, PR, merge)

| # | step | command | actor | output | seconds | what can go wrong | gap |
|---|---|---|---|---|---|---|---|
| 1 | edit in own worktree | harness worktree mode | agent | n/a | not measured | `bd init` in a worktree writes into the main checkout (SKILL gotcha, fixed .77) | none |
| 2 | gate | `just check`, bare, background | agent | green ~40 B (`gate ok: N steps (k skipped), 106s`, TW); red ~200 B | 106 s (TW), 138 to 241 s (PF runs 3, 4). CPU: non-test steps ~71 CPU s, typecheck 44 percent of it (GT); a whole test run 1,985 CPU s is the ceiling | a slot wait of 26 s behind an unrelated gate (CR 0); a red whose cause is a missing tool (CR 3.2) | red output carries pytest ids only; the agent then reads a log of 7 to 37 KB (TW #3) |
| 3 | fix, re-gate | read the red log, edit, `just check` | agent | log read ~9.4k tok (test.log 37,532 B, TW) | full gate again; no per-step rerun by rule ("never run parts alone", AGENTS block) | agent reruns a green gate "to be sure" (gate.md forbids; receipt skips it) | none |
| 4 | commit | `git commit` (prek: 7 `bd-*` hooks, `blueprint-hook`) | hook | not measured | not measured | a global `core.hooksPath` silently disables prek (audit row exists); git guesses an author when none is set: wrong identity, no error (CR 3.7) | doctor has no identity row |
| 5 | push | `git push` (pre-push) | hook | not measured | skipped when a receipt names the tree (gate.md "One run per tree"); a tree no receipt names gets the full gate | first push of a new repo loops on the beads hook (SKILL gotcha) | none |
| 6 | PR | `gh pr create` | agent | not measured | not measured | no CI by rule (gate.md "No CI"): the only enforcement is the pusher's machine | none |
| 7 | merge | merge `origin/main` into the branch, fast-forward main, `git worktree remove` | agent on the owner's yes | not measured | not measured | per-request yes only (working-with-agents.md); a worktree a day behind main fails `agents.worktrees-in-sync` | none found |

### 1.3 Upgrade a pin

| # | step | command | actor | output | seconds | what can go wrong | gap |
|---|---|---|---|---|---|---|---|
| 1 | learn a new tag exists | `just fleet-report ~/Workspaces/<repo> ...` (shelf side, manual, files only, `justfile:63`); `just stale-pins`, `just version-watch` (network, manual) | human | a table | not measured | nothing triggers it; a lagging pin is silent until someone runs it | **No owner and no trigger.** Constitution Article XI calls a lag a defect and names the instrument, not who runs it or when. Bead .12 (feedback loop) is open |
| 2 | plan | bare `blueprint` | agent | as 1.1 #3 | 44 s (run 4) | plan names pins to the new tag (run 1: "pins to v0.43.13") | none |
| 3 | apply | `apply --approve DIGEST` | agent | as 1.1 #5 | 636 to 1,379 s | the run renders with the pinned engine, the audit judged with the running one: plan never empties (fixed .162/.164, converged in run 4) | double verify (1.1 #5) |
| 4 | after apply | bare again, `just check` | agent | as 1.1 #6, #9 | 10 s, 241 s | 2 agent rows remain | as 1.1 #6 |
| 5 | pin bump of a tool | `uv run just tools` | agent | not measured | not measured | a floor raised by blueprint breaks `stack.python-uv.locked-parity` for repos locking below it (consuming-the-shelf §5) | the release note must list moved floors; who checks that is not stated |

### 1.4 Audit

| # | step | command | actor | output | seconds | what can go wrong | gap |
|---|---|---|---|---|---|---|---|
| 1 | audit | `blueprint --repo . --audit --write` | agent | 2,629 B out + 1,513 B err (11 heartbeat lines), ~1,035 tok (TW) | **591 s** (TW) | tool timeout 120 s: one timeout plus 5 poll turns, each re-billing the whole context (TW §2) | the skill never says to run it in the background (TW) |
| 2 | read the report | README in `.config/blueprint/reports/` (git-ignored) | agent | README size not measured | not measured | folder is git-ignored: lost on a fresh clone; SKILL says re-run to rebuild it | none |
| 3 | judge facts | edit `.config/blueprint.toml` | agent / human for owner rows | n/a | not measured | n/a | n/a |
| 4 | reply | the table "as printed" (SKILL §4), then the relay | agent | the table lands three times: README read, `--audit` stdout, chat reply (7,887 B + 1,513 B = ~2,350 tok, TW) | n/a | n/a | n/a |
| 5 | reabsorb | one `blueprint lacks:` bead in the shelf | agent | n/a | not measured | n/a | the feedback loop beyond the bead (release, consumer retry) is bead .12, open |

### 1.5 Release of a shelf package (blueprint is the worked case; `docs/runbooks/release-blueprint.md`)

Other packages: tags are `<package>-vX.Y.Z` (AGENTS.md); no runbook of their own was found. The pre-push tag check refuses a tag that disagrees with its version (runbook step 6).

| # | step | command | actor | output | seconds | what can go wrong | gap |
|---|---|---|---|---|---|---|---|
| 1 | release gate | `just check-all` on main's tip | agent | not measured | not measured (ceiling: 1,985 CPU s of tests, GT) | box load makes wall time swing 2 to 4x (GT) | none |
| 2 | corpus diff | `python3 -I tools/corpus_diff/corpus_diff.py` | agent | rows whose verdict moved | not measured | every `passing -> failing` needs a human call: real gap or false positive | who decides is "say so in the CHANGELOG"; no named owner |
| 3 | consumer smoke | `python3 -I tools/consumer_smoke/consumer_smoke.py` | agent | one line per command | not measured | step 3 text says `blueprint check`, a verb that no longer exists (measured here); the tool itself may differ, the runbook text is stale | stale verb in the instructions (F4) |
| 4 | bump | `release_blueprint.py bump X.Y.Z` | agent | files edited, lock, catalog, inventory | not measured | inventory must be re-emitted after merging concurrent package changes or `tag` refuses | message names the emit command (runbook step 6) |
| 5 | PR, merge | as 1.2 #6, #7 | agent, owner's yes | not measured | not measured | n/a | none |
| 6 | tag, push the tag | `release_blueprint.py tag X.Y.Z` on the merge commit | agent | not measured | not measured | refuses while HEAD does not declare X.Y.Z or a version file is uncommitted | none |
| 7 | adoption | "a separate step, with the diff from 2 as its list" (runbook step 7) | **nobody named** | n/a | n/a | consumer pins lag (PF: fda at 0.43.10 and 0.43.13 across runs; `comparison.md` snapshot: a2kay 0.43.7, ogy 0.43.0, delegate 0.43.4) | **No owner, no trigger, no step table row.** Bead .11 (convergence on the released artifact) and .12 are open |

### 1.6 Agent session start to first useful action

Consumer shape (shelf is the reference render, TW):

| # | what | actor | bytes / tokens | seconds | what can go wrong | gap |
|---|---|---|---|---|---|---|
| 1 | harness loads `AGENTS.md` | harness | 8,450 B, ~2,113 tok (managed block 2,029 B, ~507 tok) | 0 | the block restates the gate rules `gate.md` also states (3 copies of the gate rules, 2 of the clone steps, TW #5) | none |
| 2 | SessionStart: `workspace-init` | hook | 0 B stdout, 1,743 B stderr (not verified whether stderr reaches context) | 6.6 s warm (TW) | a consumer pinned at 0.43.10 has no `workspace-init` (CR 3.4) and runs `bd prime` only | none |
| 3 | SessionStart: `bd prime --hook-json` | hook | 5,513 B, ~1,378 tok, again after every compaction | not measured | its text says "Use `bd remember`", "do NOT use MEMORY.md"; shelf `AGENTS.md` says `bd` tracks work only, never `bd remember` (TW) | the two disagree and nothing names which wins |
| 4 | plugin skill list | harness | ~1,700 B, ~425 tok (estimated, TW) | 0 | n/a | n/a |
| 5 | agent reads what the map tells it | agent | shelf: "Read in this order" = doctrine 9,717 + constitution 22,317 + CONTEXT 7,019 = 39,053 B, ~9,763 tok before the first edit (TW); consumer: `docs/agents` on trigger, a typical code task 15,801 B, ~3,950 tok | not measured | whether sessions obey "read in this order" is not measured | none |
| 6 | first command | `just check` or `bd ready` | agent | n/a | on a fresh clone: `just: command not found` (1.1 #1) | as 1.1 |

Session start total, always in context: ~15,700 B, ~3,900 tok (TW), plus ~1,378 per compaction.

## 2. Merged findings: duplicates and conflicts across the three docs

### 2.1 Same defect reported twice (merged below into one row)

| defect | where it appears |
|---|---|
| empty `bd bootstrap` passes | CR 3.4; PF first run step 5 (47 s red at `beads-lint`); TW §2 row 4 |
| mise trust: diagnosis, launcher, `workspace-init` | CR 3.3; CS surprise rank 5 and removal candidate 9; TW §2 row 1; PF run 3 defect 4 |
| hook entry text vs recipe (`--frozen`) | CS surprise rank 2; PF run 4 defect 2, PF re-run D3 |
| apply refusal re-reads and slow verify | TW #10; PF defects in every run |
| fresh-clone command repeated 4 times in shelf docs | `AGENTS.md`, `docs/agents/gate.md`, `docs/agents/working-with-agents.md`, `docs/consuming-the-shelf.md` §5 (this read), plus fda `AGENTS.md:21` (CR). Any fix to the bootstrap must touch all of them or be rendered once |

### 2.2 Conflicts and what resolves each

| conflict | the two sides | resolution proposed |
|---|---|---|
| receipt file vs fewer files | .172 adds `.config/blueprint.receipt.toml` (one file); CS wants the footprint smaller and notes the receipt raises it unless the in-file `# rendered ... sha256=` header goes (CS candidate 6, 2 lines per generated file, ~14 in fda) | keep the receipt (classify reads it); drop the in-file header in the same change so the net file count is +1 and the line count is about even. Owner decision D3: the header is also the only marker a human sees in a generated file (`gate.md` line 1 shows it) |
| `--brief`, `apply --check`, `--audit --write` one-liner (TW G, F) vs one adaptive command (bead .115, retire verbs) and a small CLI surface | TW adds 2 modes and changes 1 | no new flag or verb. Make the default output compact (`--list` default to ids + concern index; bare prints the plan's blocking condition so apply's refusal is visible before it runs). A flag is added only where a default cannot carry it |
| `--json` is lossy (TW: 488 B, drops agent and owner rows, the diff, the Not-run counts) vs `--brief` | TW proposes a second summary | fix `--json` to carry the row ids and the digest; do not add `--brief` |
| harden `workspace-init` (CR rank 1: +6 lines, mise-missing message) vs delete it from consumers (CS candidate 9: plugin hook; CR 3.3: its trust gate may be unneeded) | one grows a consumer script, the other removes it | +6 lines now (it must exist before `uv` works, CS "minimum set"); a plugin-shipped one is blocked on Codex and opencode (CS). If decision D2 shows the trust gate is dead for code-free configs, it can shrink instead (~20 of 111 lines, an estimate from CR 3.3's line range, not counted) |
| pin shellcheck, jq, bd, prek, gitleaks (CR rank 2) vs fewer consumer lines (CS) | pins add lines to `mise.toml` (R) and a larger `mise.lock` (L, 459 lines in fda) | accept: 1 line per tool plus lock lines nobody reads (CS: L "costs no reading"); the alternative is a hidden-state green |
| static SessionStart pointer instead of `bd prime` (TW D) vs `AGENTS.md`: "Never `bd setup` a recipe" and bd's own guidance | the pointer is blueprint-rendered text in `.claude/settings.json` (an existing G file) | fine on file count (0 new). It departs from bd's own hook output; D5 |
| SKILL.md split into a reference (TW E) vs one skill file | adds a file in the shelf skill folder, none in a consumer | accept, shelf-side only |
| survey copied into the consumer (`docs/blueprint/survey.md`) vs the footprint goal | TW I proposes `blueprint survey` (new verb) | do not add a verb; have `relay` read the answers from the toml (TW I's other branch) or keep the survey in the git-ignored reports folder instead of a tracked consumer file |

## 3. Ranked friction list

Score = F x C x B, each 1 to 3.
- F frequency: 3 = every session or commit, 2 = once per onboard, upgrade, audit or release, 1 = rare.
- C cost: 3 = more than 10 min, more than 10k tokens, or a silent wrong result; 2 = 1 to 10 min or 1k to 10k tokens; 1 = less.
- B blocks first run: 3 = stops a fresh start from reaching a green gate, 2 = stops reaching a clean exit or done, 1 = slows only.
Ties: broken by the size of the smallest fix (cheaper first), then agent-first before human-first.

| rank | friction | F | C | B | score | merged from | side |
|---:|---|:-:|:-:|:-:|---:|---|---|
| 1 | bootstrap chain fails on a clean machine | 3 | 2 | 3 | 18 | CR 3.1 | agent |
| 2 | tool probed by a recipe but not pinned; fix text is false; green on the owner's box only | 2 | 3 | 3 | 18 | CR 3.2 | agent |
| 3 | apply takes 636 to 1,379 s; verify runs the clean clone twice | 2 | 3 | 2 | 12 | PF runs 2 to 4, TW §2 | agent |
| 4 | runbooks name retired verbs (`init`, `check`) | 2 | 2 | 3 | 12 | new, measured here | both |
| 5 | empty `bd bootstrap` is a pass | 2 | 3 | 2 | 12 | CR 3.4, PF first run, TW §2 | agent |
| 6 | mise trust policy contradicts itself | 3 | 1 | 3 | 9 | CR 3.3, CS surprise 5 | human decision |
| 7 | apply never converges two agent rows; exit stays 1 | 2 | 2 | 2 | 8 | PF re-run D3, runs 3 and 4 defect 2, CS surprise 2 | agent |
| 8 | `blueprint --list` with no prefix: 84,712 B, 21,178 tok | 2 | 3 | 1 | 6 | TW #1 | agent |
| 9 | red gate: agent opens a 7 to 37 KB log | 3 | 2 | 1 | 6 | TW #3 | agent |
| 10 | session context: `bd prime` 1,378 tok per start and compaction, contradicts AGENTS | 3 | 2 | 1 | 6 | TW #6, .114 | agent |
| 11 | release has no adoption step, no owner, runbook text stale | 2 | 3 | 1 | 6 | 1.3 #1, 1.5 #7 | human |
| 12 | green gate 106 to 241 s every cycle | 3 | 2 | 1 | 6 | GT, PF runs 3 and 4 | both |

Below the top 12 (score under 6, or unmeasured):

| friction | score | note |
|---|---:|---|
| audit table three times plus heartbeat plus 591 s, no background hint | 2x2x1 = 4 | TW #7; subsumed by a one-line `--write` stdout |
| consumer footprint: `guard.py` 302 lines, 6 same-reason overrides, `step-inputs.toml` in 4 repos (103 lines), 7 `bd-*` hooks (56 to 66 lines) | 2x2x1 = 4 | CS candidates 1 to 3; n=1 for the guard |
| shelf "Read in this order" 39,053 B | 2x2x1 = 4 | TW #2; obedience not measured |
| git identity guessed silently | 2x3x1 = 6 | CR 3.7; ties rank 12, lower on cheapness of evidence (a doctor row, one line) |
| `just --list` long doc comments 4,371 B | 3x1x1 = 3 | TW #8 |
| SKILL.md 9,615 B loaded twice per task | 3x1x1 = 3 | TW #4 |
| survey copy 3,319 B | 2x1x1 = 2 | TW #9 |
| compiler missing, shelf workspace only (`llama-cpp-python`, 37 s) | 1x2x3 = 6 for shelf contributors, 0 for consumers | CR 2.2; shelf-only, one doc line |

## 4. Top 12: problem, smallest fix, bead mapping

Pending beads referenced (open on `bd list`, 2026-12-20): .61, .12, .64, .115, .152, .8, .9, .10, .11, .14, .46, .56, .57, .60, .81, .114; in progress: .6, .105, .106, .107, .113. Closed ones are named only where a fix regressed or is partial.
"NEW" = candidate bead, not filed. Cut-off rule (roadmap.md, owner 2026-12-19): after the .5 proof, only defects the proof finds; items marked **defect** qualify, items marked **feature** need the owner's exception.

### F1. Bootstrap fails on a clean machine (rank 1, agent-first)

- Evidence: CR 3.1 and 2.1: `just tools` before mise gives `sh: just: command not found` (rc 127); after `mise install` the same message again until the shims dir is on PATH; `workspace-init` with no mise prints `env: mise: No such file or directory` and `mise install FAILED after 0s` (CR 2.2). Docs carry the line in 4 shelf files (section 2.1).
- Smallest fix: `workspace-init` (and the one doc line that replaces the four copies) prints "mise is not installed: <the install command>" and exports `~/.local/share/mise/shims` for its own children. ~6 script lines (CR). A rendered doc line, not four hand copies.
- Bead: NEW "workspace-init and the docs start from a mise that may not exist" (CR candidate 1). **defect**, found by a clean-room run, not by the .5 proof; owner call on the cut-off.

### F2. Unpinned tool, false "run `just tools`" (rank 2, agent-first)

- Evidence: CR 3.2 and 2.1: fda's `mise.toml` has no shellcheck; `shell.just:8`, `base.just:33` and the `gate.just-shellcheck` row all say "run `just tools`", which cannot install it; 3 reds (`repo:scripts`, `backend:test` 50 s, `repo:blueprint`). It is green on the owner's machine because shellcheck comes from his global mise (CR 3.2). Same pattern: `jq` in the Stop hook (`.claude/settings.json:26`), `git-lfs`.
- Smallest fix: every tool a recipe `command -v`s is a `stack.tool-pins` row; rewrite those three messages to "pin X in `.config/mise.toml`". No new mechanism: the rows exist.
- Bead: NEW (CR candidate 2). Acceptance as CR: a repo with `.sh` and no shellcheck pin fails `stack.tool-pins` on a machine that has shellcheck globally. **defect.** Cost to the owner: every consumer currently green on his machine may turn red until pinned (D7).

### F3. Apply is 10 to 23 minutes (rank 3, agent-first)

- Evidence: PF run 4 defect 1: step 2 636 s of which verify 544 s, the clean-clone `just check` ran twice (260 + 252 s). Run 3: 1,379 s (verify 423 s plus repeated clone stages in row fixes; PF run 3 defect 2, bead .165 closed). Re-run: ~1,080 s, 3 clone runs. Audit alone 591 s (TW). The tool limit is 120 s.
- Smallest fix: one verification of the final tree after all writes; a second caller found in apply's verify stage is dropped or shares the receipt (PF run 4's own fix). Plus the skill says "run in the background" (TW).
- Bead: NEW "apply verifies once" (a regression-class defect of closed .165; run 4 still shows 2x). Acceptance: apply step 2 under 400 s on fda with the same inputs as run 4 (636 s now; 636 - 252 = 384 s if the second pass goes). Related: .152 (gate time), .11 (convergence run on the released artifact). **defect.**

### F4. Retired verbs in the runbooks (rank 4, both)

- Evidence: measured here, `blueprint check` and `blueprint init` exit with `invalid choice` (`--help` lists `apply, classify, relay, gate`). Still written: `docs/runbooks/onboard-a-consumer.md:19` (`blueprint init`), `docs/runbooks/adopt-beads.md:10`, `docs/runbooks/release-blueprint.md:11` (`blueprint check`), `docs/runbooks/review-a-blueprint-row.md:54`. Bead .119 ("update --help, skill, README, consumer docs", closed) missed the runbooks.
- Smallest fix: one sweep: `init` to `bare blueprint then apply --approve`, `check` to bare `blueprint` (exit codes in `--help`). Add a docs row that fails on a verb the CLI no longer has (reads `--help`), so it cannot return.
- Bead: NEW "runbooks name retired verbs". **defect** (a closed bead's acceptance not met).

### F5. Empty `bd bootstrap` is a pass (rank 5, agent-first)

- Evidence: CR 3.4: against an unreachable or missing origin `bd bootstrap` exits 0 with `Created fresh database`; `base.just:34-38` already says lint of 0 beads exits 0 "that is no pass" but the guard is in `workspace-init` only, which a consumer at 0.43.10 does not have. PF first run step 5: red at `beads-lint` after 47 s, before any real step.
- Smallest fix: `beads-lint` in the rendered part fails with the hint `git ls-remote origin refs/dolt/data` when the database holds 0 beads on a repo that declares beads. Every consumer gets it with the next render, no script.
- Bead: NEW (CR candidate 3). **defect.**

### F6. Mise trust policy (rank 6, human decision)

- Evidence: CR 3.3: `mise install --locked` trusts the config as a side effect on mise 2026.12.4 (3 fresh homes); `base.just:105` runs `mise trust --yes .`; yet `workspace-init`, `trust-first`, `SKILL.md:21` and `gate.md` rest on "until the owner trusts it, every shim refuses". Not tested: a config with `[env]` or templates, the case where trust matters.
- Smallest fix: one test of that case (a research bead), then one of: keep the policy and remove `base.just:105`, or drop the diagnosis for code-free configs.
- Bead: NEW "decide the mise trust policy" (CR candidate 4). Needs D2. Decision first, no code.

### F7. Two agent rows never close; every apply ends at exit 1 (rank 7, agent-first)

- Evidence: PF re-run D3, run 3 and run 4 defect 2: `gate.recipe-calls` and `hooks.entry-is-the-recipe` stay agent rows after apply, run after run. CS surprise 2: the `gate` hook entry loses `--frozen` while `blueprint-hook` keeps it; `uv run blueprint` fails to spawn from the root (needs `--frozen --project backend`, `fda-docs-agent-onboarding.md:322` via CS).
- Smallest fix: apply writes the hook entry exactly as the recipe the row checks (or the row accepts the rendered form). One of the two, not both.
- Bead: NEW "apply writes what hooks.entry-is-the-recipe and gate.recipe-calls accept". Related: CS candidate 3 (hook entries as constants, a spike, prek stage passing untested). **defect.**

### F8. `blueprint --list` 84,712 B (rank 8, agent-first)

- Evidence: TW row 1 and #1: 232 lines, longest line 2,415 B; ids alone 5,325 B; `--list agents.` is 1,561 B. SKILL §1 sends the agent to `blueprint --list [prefix]` and never says "always pass a prefix".
- Smallest fix: no-arg `--list` prints ids + a one-line concern index (<= 6 KB); statements need a prefix; SKILL §1 names the prefix form. A default change, not a new flag.
- Bead: NEW (TW A). Saving ~19,800 tok per use (TW). **feature** (owner exception), but the cheapest line in this document.

### F9. Red gate has no excerpt (rank 9, agent-first)

- Evidence: TW #3: red output ~200 B then a log read; `test.log` 37,532 B (~9,383 tok), `frontend::lint.log` 7,976 B, in a green run (a red log's size is not measured).
- Smallest fix: the red summary carries the first failure excerpt, capped at 40 lines, for every step kind, not only pytest ids.
- Bead: NEW (TW B). Acceptance: red chat output <= 2 KB without opening a log. **feature.** Saving ~8,800 tok per red (TW, baseline caveat as stated).

### F10. Session context contradiction and cost (rank 10, agent-first)

- Evidence: TW row `bd prime`: 5,513 B per start and compaction; says "Use `bd remember`", "do NOT use MEMORY.md"; shelf `AGENTS.md` says never `bd remember`. Session start total ~3,900 tok (TW).
- Smallest fix: blueprint renders a static ~800 B pointer in place of `bd prime` (claim, close, `bd ready`); `AGENTS.md` already covers the rest.
- Bead: NEW (TW D); overlaps parked .114 ("standing session context cost", P4, park until levers are tested). Needs D5 (departs from bd's own hook). **feature.**

### F11. Release and adoption have no owner (rank 11, human-first)

- Evidence: 1.5 #7 and 1.3 #1: runbook step 7 "a separate step"; `just fleet-report` and `just version-watch` are manual, shelf-only, exit 0; Article XI names the instrument, not who runs it or when. PF shows fda pinned at 0.43.10 (CR) and then 0.43.13 (PF); `comparison.md`: a2kay 0.43.7, ogy 0.43.0, delegate 0.43.4.
- Smallest fix: one sentence in the runbook naming the actor and the trigger (after each tag: run `just fleet-report` over the four consumers, file one bead per lagging pin), plus F4's verb fix. No new tool.
- Bead: .12 (feedback loop friction to release to consumer retry, open) covers it; the runbook edit is NEW and tiny. **feature** unless the owner reads Article XI as already a defect.

### F12. Gate time per cycle (rank 12, both)

- Evidence: GT: non-test steps ~71 CPU s, typecheck 39.2 s (44 percent), `blueprint` step 16.4 s; blueprint's own tests are 59 percent of a whole test run (1,180 of 1,985 CPU s); `test_apply_plan.py` 225 to 360 CPU s alone. PF run 4: `backend:test` 89 s over its 60 s budget; whole `just check` 241 s with `check-extra`.
- Smallest fix: already scoped by .152 (open) and .61, .81; this reassessment adds only the ranking: it is rank 12 because it slows, not blocks.
- Bead: .152, .61, .81 (open). No new bead.

## 5. Proposed sequence

| wave | what | why first | beads |
|---|---|---|---|
| 0 (text only, no engine logic, hours) | F4 verb sweep + a docs row; F11 runbook sentence; F8 `--list` default; the single rendered bootstrap line (half of F1) | zero behaviour risk; F8 saves ~19,800 tok per use at near-zero cost; F4 unblocks the release path | NEW x3, .12 |
| 1 (clean-room defects) | F1 messages, F2 pins + rewritten messages, F5 empty-bd red | the 3 reds and 3 `command not found` that a fresh sandbox hits before any other work; each is a row or message change, no new verb | NEW x3 |
| 2 (the slow loop) | F3 verify once, F7 agent rows converge | after wave 1 the onboard path is correct; this makes it fast and exit-clean; needs a real onboard rerun on fda to prove | NEW x2, .11 |
| 3 (token features, owner exception) | F9 red excerpt, F10 static session pointer | measured savings of ~8,800 per red and ~2,300 per task (TW), but features | NEW x2, .114 |
| decide, do not build | F6 trust policy test | settles 1 script and 1 premise | NEW research |

Drop or do not start:
- `blueprint --brief`, `apply --check`, `blueprint survey` as new verbs or flags (section 2.2): folded into defaults.
- Plugin-shipped `workspace-init` (CS candidate 9): blocked on Codex and opencode, would leave a repo carrying both.
- Fold `allow.toml` lists into `blueprint.toml` (CS candidate 7): about 0 lines saved, 6 files moved, each tool reads its own path.
- CS candidate 8 (Stop-hook jq to a verb): cosmetic; the real fix is F2's pin of `jq`.
- `blueprint gate run` with `[gate.guard]` (CS candidate 1, ~360 lines in fda): n=1 consumer. Keep as a proposal; do not schedule until a second repo needs a run guard.
- Compiler doc line (CR 6): shelf-contributor only, one sentence in `docs/consuming-the-shelf.md`, no bead.
- Shelf "Read in this order" demotion (TW C): unmeasured whether sessions obey it; measure one transcript first.
- Git identity doctor row: low rank; do with the next doctor change, not before.

Open question the sequence cannot settle from these docs: whether a consumer already on 0.43.13 has the F1 and F5 fixes only after a new tag plus an apply (a 636 s run per consumer, F3). That is why F3 is wave 2, not later: every earlier fix reaches consumers through it.

## 6. Owner decisions this needs

| id | decision | default recommended |
|---|---|---|
| D1 | Cut-off exception: file waves 0 and 1 (6 beads) and wave 2 (2 beads) as defects; waves 3 as features | yes to defects; features one by one |
| D2 | Mise trust policy: run the `[env]`/template test first? | yes, research bead, no code until it answers |
| D3 | Receipt (.172) plus dropping the in-file `sha256=` header: net +1 file | drop the header; keep the receipt |
| D4 | `--list` with no prefix prints ids + concern index (behaviour change; a script that parses it breaks) | yes, no known script reads it |
| D5 | Replace the `bd prime` SessionStart output with a rendered ~800 B pointer; resolve the `bd remember` contradiction in favour of `AGENTS.md` | yes, after F9 |
| D6 | `blueprint gate run` guard verb: schedule or park until a second consumer | park |
| D7 | F2 makes unpinned tools red on every consumer that is green only on the owner's machine: accept the one-time cleanup of a2kay, ogy, delegate, fda | yes |
| D8 | Who runs adoption after a blueprint tag, and when (F11) | the session that tags runs `fleet-report` and files one bead per lagging pin |

## 7. Not measured (said once)

- Pre-commit hook time, pre-push time with no receipt, PR and merge time, `apply` stdout size, every release step's seconds.
- Whether SessionStart stderr reaches the model (TW assumes no).
- Whether sessions obey "Read in this order".
- Red gate log sizes (only green-run sizes exist).
- Mise trust on a config with `[env]` or templates.
- A truly offline clean room (CR: proxy vars were not honoured by mise or uv).
- `proof5-a`: a fifth proof clone cited by TW and CS with no table on main.
