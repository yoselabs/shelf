# Agent quality of life: what makes an agent succeed on the first call (shelf-nbmm.177)

Written 2026-12-20. Research and design only: no code changed, no bead filed. Every bead marked NEW is a proposal for the owner.
Question (owner, epic comment 2026-12-20): which features make an AI agent succeed on the first call when it uses blueprint, its CLIs and
onboarded repos, and spend fewer tokens. Agents first; humans are .178.

## 0. Sources, rules

- CR = `clean-room.md` (.174), CS = `consumer-scripts.md` (.175), TW = `token-waste.md` (.176), PF = `proof-fda-docs-agent.md`, all on main.
  WR = `workflow-reassessment.md` (.173), read from the `agent-a36894f9bca662186` worktree, not on main yet; its row/section numbers may move
  when it lands. Tokens = bytes / 4 (TW's rule).
- Measured here: `blueprint --help` (exit-code paragraph covers bare `blueprint` only); `packages/blueprint/src/blueprint/__main__.py`,
  `status.py` (`Next:` line exists, `_next`, lines 192-203), `gate_fix.py` (`fix` prints touched files and exits with ruff's code), the
  `just doctor` recipe (`just/base.just:85-97`). Nothing else is new measurement; the rest is lifted from the cited docs.
- A feature enters only with a cited problem. Features with none are in section 6 (rejected).
- Cut-off rule (WR section 4, owner 2026-12-19): after the .5 proof only defects qualify; each feature is tagged **defect** or **feature**
  (a feature needs the owner's exception).
- Cost: S <= 1 day, M 2-4 days, L > 4 days. Sized by reading the code surface, not by building: estimates.

## 1. The principles, each tested against the evidence

| principle | state today | evidence |
|---|---|---|
| one command per intent | mostly met: `blueprint` (read), `apply --approve D` (write), `just check` (gate). Gate steps are `blueprint gate <step>`; `--help` says "you rarely type one" | `--help` measured; PF steps 1-2 |
| machine-readable, stable shape | partly: `--json` exists but is lossy (488 B, drops agent and owner rows, diff, Not-run counts) and carries no schema version | TW row `blueprint --json`; WR 2.2 |
| `Next:` line naming the exact next command | met for bare `blueprint` (`status.py` `_next`); missing in `relay` errors (`no row X: blueprint --list names the rows` names a verb, not the command with the prefix), red gate (names a log path), apply refusal | `__main__.py:_friction_bead`; TW red gate row; PF run 3 step 4 |
| errors name the fix and the exact command | best case: `workspace-init` trust diagnosis (CR 2.2 "best message in the set"). Worst: `sh: just: command not found`, `env: mise: No such file or directory`, and a **false** fix ("run `just tools`" when the tool is not pinned) | CR 2.1, 2.2, 3.2 |
| small default output, pointer to detail | broken: `blueprint --list` 84,712 B; audit 2,629 B printed three times; red gate then a 7-37 KB log read | TW rows 1, 3, 7 |
| idempotent | met: re-run of apply "nothing to write", tree hash identical; failed apply restores every file (runs 3, 4) | PF run 3 step 6, run 4 |
| no interactive prompt | met by design (digest binds the plan; no TTY prompt). `bd bootstrap` prints a telemetry notice, silenced by `BD_DISABLE_METRICS` | CR 1.3 |
| deterministic exit codes with a documented meaning | **inconsistent**: bare `blueprint` documents 0/1/2 (2 = "nothing fails but something could not be checked"); `apply` also exits 2 meaning "refused, nothing written" (PF runs 1-4); trust diagnosis is 3; `render --check` and `fix` use 1 for different things. No table covers apply, relay, classify, gate | `--help` measured; PF steps 2 and 4 |
| cheap summary | none: `--json` is lossy, bare text is 1,861 B (465 tok) | TW rows 1-2 |
| discoverable without 21k tokens | broken (`--list`); SKILL §1 names `--list [prefix]` and never says "always pass a prefix" | TW #1 |
| a doctor for the clean-room prerequisites | half there: `just doctor` exists but needs `just`, the first thing missing on a clean machine | CR 2.1 step 0; `base.just:85-97` |
| skills load on demand | met: `disable-model-invocation: true`, 0 tok until `/blueprint`; but once loaded SKILL.md is 9,615 B (2,404 tok) x 2 per task | TW skill rows |

## 2. Quick wins (<= 1 day each, saving measured)

Ranked by tokens saved per use x how often it is hit, then by cost. S unless stated.

### Q1. `blueprint --list` with no prefix prints ids + a one-line concern index (rank 1)

- Problem: no-arg `--list` = 84,712 B, 232 lines, longest line 2,415 B, **21,178 tok** (TW #1). SKILL §1 sends agents to it. `--list agents.` is 1,561 B.
- Behaviour: no argument -> ids (5,325 B) grouped under their concern with the row count (<= 6 KB total, TW candidate A); a prefix prints statements as today; the output ends `Next: blueprint --list <prefix>`. SKILL §1 says "pass a prefix".
- Saving: ~19,800 tok per use (TW). Cost: S. Tag: **feature** (WR F8: cheapest line in the doc).
- Test: `Given a repo, When I run "blueprint --list", Then stdout is <= 6,144 bytes and ends with a "Next:" line`; plus `--list agents.` still prints statements.
- Conflicts: a default change; a script parsing the output breaks (none known, WR D4). No new flag.
- Overlap: NEW bead A in TW / WR F8. No pending bead. **Owner decision D4** (behaviour change).

### Q2. A red `just check` prints the first failure excerpt for every step kind (rank 2)

- Problem: red = ~200 B then the agent reads a log: `test.log` 37,532 B (9,383 tok), `frontend::lint.log` 7,976 B (TW #3; baseline is a green-run log, a red log's size is not measured).
- Behaviour: the red summary adds, per failed step, the first failure excerpt capped at 40 lines, then `Next: fix, then just check (do not run the step alone)` and the log path. Output stays bare (no `|`), so the agent never needs `tail`.
- Saving: ~8,800 tok per red (TW). Cost: M (each runner kind: pytest, ruff, node, shell, arch each need an excerpt rule; today only pytest ids ride along).
- Test: `Given a repo whose test step fails, When "just check" runs, Then stdout is <= 2,048 bytes, names the failing test and its assertion line, and ends with the log path`; one scenario per runner kind.
- Conflicts: none with the "never run parts alone" rule (it makes it cheaper to obey); adds output the gate-runner must own.
- Overlap: NEW bead B (TW, WR F9). Related .152 (gate time) only in sharing the runner. Tag: **feature**.

### Q3. First-run errors name a fix that works (rank 3, clean-room defects)

- Problem: `sh: just: command not found` and `env: mise: No such file or directory` name nothing (CR 2.1 steps 0 and 2, CR 2.2); "run `just tools`" is false for an unpinned tool and produced **3 unrelated reds** in a 85 s cold run (CR 2.1, 3.2); the doc'd first command cannot run on a clean machine (CR 3.1); `bd bootstrap` against a dead origin exits 0 with an empty tracker (CR 3.4, PF first run step 5: 47 s red at `beads-lint`).
- Behaviour:
  - `workspace-init`: when `mise` is missing print `mise is not installed: <the one install command>; then put ~/.local/share/mise/shims on PATH` and export the shims dir for its own children (~6 lines, CR candidate 1).
  - rewrite the `shell.just:8`, `base.just:33`, `gate.just-shellcheck` messages to `pin <tool> in .config/mise.toml` (CR 3.2).
  - `beads-lint` fails on 0 beads in a repo that declares beads, hint `git ls-remote origin refs/dolt/data` (CR 3.4).
- Saving: not tokens; first-run failures (3 reds, 3 `command not found`, 1 wasted 47 s gate) that no agent can fix without reading code. Cost: S each. Tag: **defect** (found by a clean-room run; owner call on the cut-off, WR D1).
- Test: `Given a PATH with no mise, When workspace-init runs, Then stderr names the install command and exit is 3`; `Given a repo with .sh files and no shellcheck pin, Then stack.tool-pins fails and its fix text says "pin shellcheck"`.
- Conflicts: grows `workspace-init` by ~6 lines in a consumer (CS wants fewer lines); D7: every consumer green only on the owner's machine turns red until pinned.
- Overlap: NEW beads CR candidates 1-3 / WR F1, F2, F5. No pending bead.

### Q4. Exit codes one table for every verb, in `--help` (rank 4)

- Problem: `--help` documents only bare `blueprint` (0 / 1 / 2). `apply` returns 2 for "refused, nothing written" (PF runs 1, 4, run 3 step 4), trust diagnosis returns 3, `render --check` returns 1 for "differs", `fix` returns ruff's code. An agent reading rc=2 cannot tell "not checked" from "apply refused" without the text.
- Behaviour: one table, one meaning per code across the CLI: 0 done / nothing to do, 1 the repo is not green (rows fail), 2 could not check (never a pass), 3 host problem (trust, missing tool), 4 refused by a guard (plan changed, dirty files, legacy parts); printed in `--help` and asserted by a test over every verb.
- Saving: removes the guess after every non-zero exit; not measured in tokens. Cost: S (a constant table and a test; changing apply 2 -> 4 is the only code change). Tag: **feature**.
- Test: `Given each verb in --help, When it fails each documented way, Then its exit code is the table's` (table-driven pytest).
- Conflicts: changing apply's 2 to 4 breaks a caller that reads rc=2; the skill and PF notes name rc 2 (grep before changing). Overlap: .57 (render C/D includes "check exit on read-only"), .115 (one command pair, which would own the table). **Owner decision** on the numbers.

### Q5. `--audit --write` prints one line and says "background" (rank 5)

- Problem: the audit table reaches the context three times (README read, `--audit` stdout, chat reply): 7,887 B + 1,513 B heartbeat = ~2,350 tok (TW #7); the audit runs 591 s against a 120 s tool limit = 1 timeout + 5 poll turns, each re-billing the context (TW §2); the skill never says "run in the background".
- Behaviour: with `--write` stdout is `audit: 109 rows, 4 fail, 2 not checked; report .config/blueprint/reports/README.md; Next: read that file`; stderr is one `running, ~10 min, run in the background` line instead of 11 heartbeats; SKILL §2 says "background". SKILL §4 stops asking for the table "as printed" and asks for the README link plus the Need-from-you list.
- Saving: ~1,700 tok per audit (TW) + 5 poll turns. Cost: S. Tag: **feature**. Test: `When "blueprint --audit --write" runs, Then stdout is <= 300 bytes and stderr has one line`.
- Conflicts: changes what SKILL §4 says the reply is (the owner reads the table in chat today). Overlap: NEW bead F (TW). **Owner decision**: whether the owner still wants the table in chat.

### Q6. `--json` carries everything the text carries, plus a schema version (rank 6)

- Problem: `--json` is 488 B and drops the agent and owner rows, the diff and the Not-run counts (TW), so an agent that wants a parse calls both forms. TW proposed a second summary (`--brief`); WR 2.2 rejects a new flag.
- Behaviour: `--json` = state, detected, every row id with its fixer (auto / agent / owner), the digest, `next` (the command string), `not_run` counts; keys sorted, `"schema": 1`; the diff text stays out (a path list instead). That is the cheap, stable summary; no `--brief`.
- Saving: ~340 tok per run that now needs two calls (TW #10, `--json` hidden 1,373 B); removes a retry class. Cost: S. Tag: **feature**.
- Test: `Given a repo with agent and owner rows, When "blueprint --json" runs, Then every row id in the text plan appears in the JSON, the keys match a checked-in schema, and "next" equals the text's Next line`.
- Conflicts: none if no new flag. Overlap: .115 (adaptive command pair) must keep the same shape; .46 (json digest on a blocked plan, open, covers part of the digest side).

### Q7. Bare `blueprint` says when `apply` would refuse (rank 7)

- Problem: apply refuses after 50-120 s with nothing written: legacy parts (27-50 s, 2:01 min in the ogy run), "uncommitted changes in files it would overwrite" (56 s, PF run 3 step 4). 2-3 applies and 2-3 re-reads of a 1,861 B plan = ~1,100 tok + 100-240 s with zero progress (TW §2, #10). The refusal appears only at apply.
- Behaviour: the plan runs apply's cheap refusals (dirty owned files, legacy parts, untrusted config) and prints `Next: blocked: <rows>; <exact step>` instead of `apply --approve D` when apply would refuse. `status.py` `_next` already prints `blocked:` for stuck rows; this widens what counts as stuck. No `apply --check` (WR 2.2).
- Saving: ~1,100 tok + 100-240 s per refused loop (TW #10). Cost: M (the refusal checks must be callable without writing). Tag: **defect-class** (a retry loop) / **feature** for the extra checks.
- Test: `Given a tree with uncommitted changes in an owned file, When "blueprint" runs, Then Next names the dirty file and no apply digest`.
- Conflicts: plan gets slower by the refusal checks (target < 10 s). Overlap: .46 (blocked-plan digest), .56 (apply git hardening); not covered by any pending bead's acceptance.

### Q8. Every error ends with `Next:` and one exact command (rank 8)

- Problem: `no row X: \`blueprint --list\` names the rows` (`__main__.py:_friction_bead`) names a verb, not `blueprint --list <prefix>` (21,178 tok if the agent takes it literally); `relay` without a survey says "fill the survey" (no path); red gate prints a log path only. The best message (trust diagnosis) ends with `Then re-run` (CR 2.2) and is the template.
- Behaviour: one helper `fail(problem, fix_command)` used by relay, friction-bead, gate red, guard; format `<problem>. Next: <command>`; a test greps every refusal text in the engine for `Next:`.
- Saving: removes one retry per error (~1 call, ~500-2,000 tok of re-read). Cost: S-M (a helper plus a sweep of ~30 messages; count not measured). Tag: **feature**.
- Test: `Given each refusal path in a registry, When it fires, Then the last line starts with "Next:" and the command parses with --help`.
- Conflicts: a message-wording sweep touches many files (editing.md "more than three sites"); do it with Q4's table. Overlap: .57 (refusal wording, open).

### Q9. SKILL.md: Gotchas, §5, §6 into a reference file read when the run reaches them (rank 9)

- Problem: SKILL.md is 9,615 B (2,404 tok) loaded at invoke and again at resume; Gotchas 2,045 B + §5 713 B + §6 640 B = 2,698 B are used late or never (TW #4).
- Behaviour: SKILL.md <= 6.5 KB; the three sections move to `skills/blueprint/reference.md`, referenced by "read when you reach X". Same rule as writing-for-agents "Read by trigger".
- Saving: ~1,350 tok per task (TW). Cost: S. Tag: **feature**, shelf-side only (no consumer file).
- Test: `Given SKILL.md, Then it is <= 6,656 bytes and every link in it resolves`.
- Conflicts: the skill-authoring doc must agree; the loss risk is a rule an agent now misses: list the old rules and check each (writing-for-agents "Changing a text"). Overlap: NEW bead E (TW).

### Q10. Red gate and `just --list` boilerplate (rank 10)

- Problem: `just --list` 4,371 B read twice (2,186 tok, TW #8); `blueprint.log` 2,155 B, of which 6 identical "not checked: no standard yet" lines and 4 waiver warnings (TW row, bead J).
- Behaviour: recipe doc comments capped at one ~60-char line (1,759 B); the log prints each repeated warning once as a count.
- Saving: ~1,300 tok per two reads; ~300 per red. Cost: S each. Tag: **feature**. Test: `just --list` <= 2 KB; `blueprint.log` <= 1 KB on a repo with waivers.
- Overlap: NEW beads H, J (TW). Last in the quick list: small and every item is polish.

## 3. Structural (> 1 day, or a design the owner must choose)

### S1. `workspace-init --doctor` (or the first lines of `workspace-init` as doctor) covers the clean-room prerequisites (M)

- Problem: `just doctor` exists (`base.just:85-97`) and checks git / just / uv / mise on PATH, `mise ls --missing`. It cannot run when `just` is the missing tool, which is the first failure on a clean machine (CR 2.1 step 0). It has no row for: mise shims dir on PATH (CR 3.1), unpinned tools a recipe probes (shellcheck, jq, git-lfs; CR 3.2), git identity (CR 3.7: commit made as the OS account, no error), an empty `bd` database (CR 3.4), a C compiler where a dependency needs one (CR 2.2).
- Proposal: no new verb (WR 2.2 and .115 retire verbs). The probe lives in `workspace-init`, which runs before `uv` works (CS "minimum set"), as `sh .config/blueprint/workspace-init --check`: read-only, one line per missing piece with its fix command, exit 3 on any (Q4 table). `just doctor` calls it. SessionStart already runs workspace-init, so the agent gets the diagnosis on its own and never types a doctor command.
- Saving: a clean-room first run is ~110 s with 3 reds and up to 3 `command not found` (CR 2.1); each is a retry. Cost: M (the script grows beyond the +6 lines of Q3; CS counts 111 lines already: this works against "fewer scripts").
- Test: `Given a sandbox PATH missing one tool at a time (CR 2.2's table), When "workspace-init --check" runs, Then each case prints the matching fix line and exits 3` (CR already owns the matrix and a runner).
- Conflicts: **adds consumer script lines** (CS), and a mode on a script. Counter: the script exists in every consumer; and moving it into the engine fails the bootstrap (needs uv). Overlap: NEW CR candidates 1 and 3 cover part (git identity and the compiler line have no candidate bead). **Owner decision D8-equivalent**: how much a consumer script may grow.

### S2. One adaptive command pair (retire `init`, `check`; fold `classify`, `relay` flags)

- Problem: three docs still name retired verbs: `blueprint init` (`docs/runbooks/onboard-a-consumer.md:19`), `blueprint check` (`release-blueprint.md:11`, `adopt-beads.md:10`, `review-a-blueprint-row.md:54`); measured: both exit `invalid choice` (WR F4). An agent that follows a runbook fails on the first call.
- Proposal: this is bead **.115** (open): bare = read, apply = write. This document adds only what the pair must carry for agents: Q4's exit table, Q6's JSON shape, Q7's blocked `Next:`. Plus a docs row that fails when a doc names a verb `--help` does not list (WR F4).
- Cost: L for .115 (not mine to size); the docs-row sweep is S and can ship first (**defect**, WR F4 NEW bead).
- Test: `Given every "blueprint <word>" in docs/ and skills/, Then <word> is a verb in --help`.
- Overlap: .115, .119 (closed, missed the runbooks).

### S3. Static session pointer instead of `bd prime` (M)

- Problem: `bd prime --hook-json` is 5,513 B (1,378 tok) at every start and compaction, and says "Use `bd remember`", "do NOT use MEMORY.md" while shelf AGENTS.md says never `bd remember` (TW row, WR F10). A wrong instruction injected into every session is also a first-call failure.
- Proposal: blueprint renders a ~800 B pointer (claim, close, `bd ready`) into `.claude/settings.json` (an existing G file, 0 new files, WR 2.2). AGENTS.md already carries the rest.
- Saving: ~2,300 tok per task with one compaction (TW #6). Cost: M. Tag: **feature**.
- Test: `Given a rendered consumer, Then the SessionStart hook output is <= 1,024 bytes and contains no "bd remember"`.
- Conflicts: departs from bd's own hook; every future bd change to its prime text no longer reaches agents. Overlap: parked **.114**. **Owner decision D5**.

### S4. Apply verifies once (the 10-23 minute run)

- Problem: apply is 636-1,379 s; the clean-clone `just check` runs twice (260 + 252 s) (PF run 4 defect 1, WR F3). Each poll turn re-bills the context; at 120 s per tool call a 636 s apply is 5+ turns.
- Proposal: one verification of the final tree. Agent-first feature on top: apply prints one heartbeat line and a final `Next:` line, so a backgrounded run costs one turn (same shape as Q5).
- Saving: ~250 s per apply and ~2 poll turns. Cost: M-L (the verify stage is shared by row fixes). Tag: **defect** (regression class of closed .165).
- Test: `Given fda with run 4's inputs, When apply runs, Then the clean-clone gate runs once` (a counter on the verify stage, not a wall-clock assertion).
- Overlap: NEW (WR F3); related .152, .11.

### S5. Apply writes what the audit accepts (the two rows that never close)

- Problem: `gate.recipe-calls` and `hooks.entry-is-the-recipe` stay agent rows after every apply; exit stays 1; an agent loops on "nothing to write, 2 rows open" (PF re-run D3, runs 3 and 4 defect 2, CS surprise 2, WR F7).
- Proposal: apply writes the hook entry exactly as the recipe (or the row accepts the rendered form). Effect for agents: a converged repo gives exit 0 and an empty plan, the only unambiguous "done" signal.
- Saving: removes a never-ending retry; not tokens. Cost: M. Tag: **defect**. Test: `Given a repo after apply, When "blueprint" runs, Then the plan is empty and the agent rows are zero` (the run-4 rerun on fda).
- Overlap: NEW (WR F7); .64 (dogfood: shelf passes every checkpoint) shares the same family.

### S6. `fix`-style verbs that name what they touched

- Problem: none seen. `gate_fix.py` already prints `fix: N files read, M touched` and `fixed <file>` per file, and refuses rather than widen: this is the model to copy. Recorded as a **good pattern, not a proposal**: new write verbs follow it (print counts + touched paths + a refusal that says nothing was touched).

## 4. Summary table

| rank | id | feature | saving (cited) | cost | tag | pending bead overlap | owner decision |
|---:|---|---|---|:-:|---|---|---|
| 1 | Q1 | `--list` default = ids + concern index | ~19,800 tok per use (TW #1) | S | feature | none (NEW A) | D4 |
| 2 | Q2 | red gate prints first failure excerpt | ~8,800 tok per red (TW #3) | M | feature | none (NEW B) | exception |
| 3 | Q3 | first-run errors name a working fix | 3 reds + 3 `command not found` per clean machine (CR 2.1) | S x3 | defect | none (NEW CR 1-3) | D1, D7 |
| 4 | Q4 | one exit-code table, in `--help` | removes a guess per non-zero exit | S | feature | .57, .115 | yes: numbers |
| 5 | Q5 | `--audit --write` one line + background | ~1,700 tok + 5 poll turns (TW #7) | S | feature | none (NEW F) | yes: table in chat |
| 6 | Q6 | `--json` complete, `schema` field | ~340 tok per run, one call fewer | S | feature | .46 (digest part) | no |
| 7 | Q7 | bare tells when apply would refuse | ~1,100 tok + 100-240 s per refused loop (TW #10) | M | defect-class | .46, .56 partly | no |
| 8 | Q8 | every error ends in `Next: <command>` | one retry per error | S-M | feature | .57 | no |
| 9 | Q9 | SKILL.md split | ~1,350 tok per task (TW #4) | S | feature | none (NEW E) | no |
| 10 | Q10 | `just --list` and `blueprint.log` trimmed | ~1,300 + ~300 tok (TW #8, J) | S | feature | none (NEW H, J) | no |
| 11 | S1 | `workspace-init --check` as the doctor | clean room 3 reds, 3 not-found | M | defect/feature | none | script-growth call |
| 12 | S2 | one command pair + docs verb row | runbook first call fails (WR F4) | S (docs row) / L (.115) | defect | .115 | .115 owns |
| 13 | S3 | static session pointer | ~2,300 tok per task (TW #6) | M | feature | .114 | D5 |
| 14 | S4 | apply verifies once | ~250 s and 2 poll turns per apply | M-L | defect | .152, .11 | no |
| 15 | S5 | apply writes what the audit accepts | exit 0 + empty plan as "done" | M | defect | .64 | no |

Quick-win total, if Q1, Q2, Q5, Q9, Q10 land: ~32,000 tok saved on one onboarding task that lists, goes red once, audits once and loads the skill
twice (sum of cited per-use savings; not a measured session, and TW's caveat on #2 and red-log sizes applies). Q1 is ~60 percent of it.

## 5. Duplicates and decisions

Duplicate pending beads (already open, adding nothing to file):

| feature | pending bead | relation |
|---|---|---|
| S2 | .115 adaptive command pair | same work; this doc only fixes what the pair must carry (Q4, Q6, Q7) |
| S3 | .114 standing session context (parked) | same lever; park until the owner decides D5 |
| S4, S5 | .152 gate time, .11 convergence on the released artifact, .64 dogfood | adjacent; none states "verify once" or "agent rows converge" as acceptance |
| Q4, Q8 | .57 render C/D (refusal wording, check exit on read-only) | partial: only the render verb |
| Q6, Q7 | .46 plan/approval C/D (json digest on a blocked plan) | partial: the digest on a blocked plan only |

No pending bead covers Q1, Q2, Q3, Q5, Q9, Q10, S1. All are the unfiled NEW candidates of TW (A, B, E, F, H, J) and CR (1-3), carried through WR.

Needs an owner decision (nothing here is decided):

| id | decision | recommended |
|---|---|---|
| D1 | cut-off exception: Q3, S4, S5 as defects; the other features one by one (WR D1) | yes to defects |
| D4 | `--list` no-arg behaviour change (Q1) | yes |
| D5 | replace `bd prime` output (S3) | yes, after Q2 |
| D7 | Q3 turns every consumer that is green only on the owner's machine red until pinned | yes |
| D9 (new) | exit-code numbers (Q4): apply refused 2 -> 4, host problem stays 3 | yes; a caller reading rc=2 for apply must be grepped first |
| D10 (new) | does the owner still want the audit table in chat (Q5)? | no: README link plus Need-from-you |
| D11 (new) | how much a consumer script may grow for the doctor (S1: +6 lines for Q3, more for `--check`) | accept up to ~30 lines; CS shows the script is 111 lines already |

## 6. Rejected (no evidence, or the evidence argues against it)

| proposal | verdict | why |
|---|---|---|
| a `blueprint doctor` verb | ❌ | WR 2.2 and .115 retire verbs; the failing case is "no uv, no just", where a verb cannot run. S1 puts it in `workspace-init`. |
| `blueprint --brief` | ❌ | WR 2.2: fix `--json` (Q6) and compact the default instead; two summaries drift. |
| `apply --check` (dry run flag) | ❌ | Q7 folds it into bare `blueprint`: one read command, no flag. |
| `blueprint survey` verb | ❌ | WR 2.2: have `relay` read the answers from the toml, or keep the survey in the git-ignored reports folder. Saves ~800 tok, adds a verb. |
| interactive prompts or `--yes` flags | ❌ | None exist today; the digest is the consent. Adding either would add a mode for a problem nobody hit. |
| a machine-readable `--json` on every gate step | untested | No evidence an agent parses gate output; the red excerpt (Q2) serves the agent. Revisit if an agent loop is seen to parse. |
| plugin-shipped `workspace-init`, `blueprint gate run` guard verb, `allow.toml` folding | ❌ / parked | WR section 5 "Drop"; not agent-first. |
| a persistent agent memory file for blueprint state | ❌ | AGENTS.md: `bd` and files are truth; no memory store. The receipt (.172) and `docs/blueprint/` already hold state. |
| shortening AGENTS.md itself | ❌ | TW "Not ranked": 2,113 tok per session is context, not waste; the managed-block duplicate (507 tok) is the only candidate and is ~300 tok per task (TW #5). |
| demoting shelf "Read in this order" (39,053 B) | untested | TW #2 and WR section 5: unmeasured whether sessions obey it; measure one transcript first. |

## 7. Not measured, said plainly

- Output size of `apply` on stdout, the red-gate log size of a real red run, the README size of `--audit --write`, the count of refusal messages in the engine (Q8 sizing), pre-commit and pre-push seconds.
- Whether SessionStart stderr reaches the model (TW assumes it does not).
- No transcript was read to see how often an agent actually calls `--list` with no prefix, opens a red log, or retries a refused apply; the savings above are per use, not per session average.
- Prompt caching makes always-in-context text cheaper than on-demand text (TW); the ranking by bytes slightly overstates always-loaded items (S3, Q9) against on-demand ones (Q1).
- Costs S/M/L are reading-based estimates, not built.
