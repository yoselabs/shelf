# Context-aware blueprint: detect the situation from the working directory, name the one next command (shelf-nbmm.179)

Written 2026-12-20. Design only: no code changed, no bead filed or touched. Owner request (epic comment 2026-12-20, verbatim): "blueprint CLIs
should be more aware of what's going on in the repository. So if we could simplify experience for AI and make things automatic in terms of
detection, suggestion, what to do and what to use, based on working directory in which it was directed to be run."

## 0. Sources, method, rules

- Code read at main `f8009f34`: `packages/blueprint/src/blueprint/{__main__,status,plan,relay,mise_trust,gate_fix,projects,init,preset,pinned_render,upgrade,workspace_init}.py`,
  `.config/blueprint/workspace-init`, `just/base.just` (`doctor`), `packages/gate-runner/src/gate_runner/{cli,runlog}.py`, `skills/blueprint/SKILL.md`.
- Evidence docs: main: `clean-room.md` (CR), `token-waste.md` (TW), `consumer-scripts.md` (CS), `proof-fda-docs-agent.md` (PF). Not on main yet, read from
  worktrees: `agent-qol.md` (QOL, .177, sections Q1-Q10, S1-S6) and `workflow-reassessment.md` (WR, .173, F1-F10, D1-D11). Their numbering may move.
- Measured here, read-only, in the scratch clone `proof5-a` (an fda-docs-agent clone, already applied once, 13 changed files) and an empty non-git
  folder `c/norepo`, engine = this worktree (`uv run --offline --project packages/blueprint blueprint ...`). No apply ran (the one apply call was a
  bogus digest that the engine refuses before any write; git status unchanged afterwards). The real fda repo was not touched.
- Tokens = bytes / 4 (TW's rule). Cost: S <= 1 day, M 2-4 days, L > 4 days, estimates from reading the code, nothing built.
- Cut-off (owner 2026-12-19, roadmap.md): after the .5 proof only defects qualify; features need the owner's exception. Each row below is tagged.

## 1. What exists today (the base this builds on)

| fact | evidence |
|---|---|
| Bare `blueprint` already prints `State`, `Detected`, `Plan`, `Not run`, `Digest`, and a last line `Next: ...` | `status.py:163-203` (`text`, `_next`) |
| `--json` has `state`, `detected`, `writes`, `drift`, `digest`, `next`, `not_run`; no `schema`, no row ids, no who | `status.py:213-226`; measured 488 B |
| States are `new`, `stale`, `failing`, `current` | `status.py:64-71` |
| `locate()` finds repo root and, in a repo with more than one project, the project folder; outside git the folder itself is "the repo" | `projects.py:124-147` |
| Bare ignores the project half: `root, _ = locate(...)` | `__main__.py:219`; measured: bare from `proof5-a/backend/` prints the same 1,861 B as from the root |
| `mise_trust.diagnosis` is called by bare, `apply`, `relay`, `gate render`, `gate blueprint` only; exit 3 | `mise_trust.py:22-45`; `status.py:241,309`; `__main__.py:237,284,302` |
| `init._linked_worktree` knows a linked worktree, used only by the beads install step | `init.py:215-232` |
| `preset.is_shelf` knows "this is the shelf", used only by `gate preset` | `preset.py:127,175` |
| `pinned_render.drift` renders with the pinned engine, so bare's plan matches the gate | `pinned_render.py:78-93`; `status.py:100-105` |
| `workspace-init` diagnoses untrusted mise (exit 3), runs install/sync/bootstrap/prek once per worktree via a marker | `.config/blueprint/workspace-init:44-110` |
| `just doctor` checks git/just/uv/mise on PATH and pinned tools; cannot run when `just` is the missing tool | `base.just:85-97`; CR 2.1 step 0 |
| gate-runner writes `summary.json` per run and a worktree-latest copy (steps, why, state, rerun) | `gate_runner/runlog.py:6,38,82-147` |
| The only `Next:` lines today are bare's and the trust diagnosis's `Then re-run`; every other refusal ends without one | `status.py:192`; `workspace-init:67`; QOL Q8 |

Preflight probes are cheap: `git rev-parse` 15 ms, `mise trust --show` 17 ms (measured here). A full bare run is 11 s in `proof5-a` (audit 8 s, plan
3 s), 52 s with a bare engine env in the shelf worktree, 154 s cold in the shelf (measured). So the situation can be known 1000x faster than the plan.

## 2. Two defects found while measuring (both qualify under the cut-off)

### D-1. Outside a repo, bare blueprint plans to write into the folder and says `Next: apply`

Measured, empty folder with no `.git`: exit 1, 1,529 B, `State: new`, `git: not a git repository`, plan "would change: justfile: ...", and
`Next: blueprint apply --approve c4456321efbc`. `locate` returns the folder as root when `git rev-parse` fails (`projects.py:138-139`) and nothing
downstream objects (`status.py:80-86` prints the git state as a detail line). An agent started in `~` or a scratch dir is told to approve a write
into it. Also `blueprint classify` there says `set 0 (0 recorded files)`, exit 0, and `relay` says "fill the survey" (no repo is not a missing survey).

### D-2. `--repo` placed before a verb is silently ignored

`--repo` is declared twice: on the top parser as `dest="bare_repo"` (`__main__.py:99`) and on each verb parser (`apply`, `classify`, `relay`, `gate *`).
`blueprint --repo X apply --approve D` therefore runs against the cwd. Measured: `blueprint --repo proof5-a apply --approve deadbeef0000` run from
the shelf worktree judged the shelf worktree (refusal named digest `0e42826797df`, the shelf's, after 52 s); `blueprint --repo proof5-a gate preset`
answered `this IS the shelf`. Same with `classify`, `relay`, `gate fix`. With a real digest this is a write into the wrong repo. Fix: one `--repo`
(a parent parser shared by all verbs). S, **defect**.

## 3. The situation table

Columns: **detected today** = Y (file:line) / partly / N. **exit** uses the table in section 5. **who** = who acts on `Next`: agent / owner / none.
Resolution is ordered: the first row that matches wins, so the agent reads one situation, not a pile. Rows 1-9 run before any audit (preflight, ms);
rows 10-19 come from the plan or the last gate.

| # | situation id | detection signal (exact check) | message (<= 2 lines) | exact next command | tool to use | exit | who | detected today |
|--:|---|---|---|---|---|--:|---|---|
| 1 | `no-repo` | `git rev-parse --show-toplevel` fails and no `.git` in cwd or parents | `not inside a git repository: <cwd>` / `blueprint judges a repo; nothing was read` | `cd <repo>` (empty folder: `git init`), then `blueprint` | git | 3 | agent | N. Measured D-1: plans a write, `Next: apply` (`projects.py:138`) |
| 2 | `engine-env-incomplete` | the running engine cannot import a dependency (`any-knowledge`): the runner already detects it | `blueprint runs without its environment: agent-doc templates unavailable` / `this engine is not the repo's pinned one` | `uv sync --locked && uv run blueprint` (in the repo) | uv | 3 | agent | Y `runner.py:129,390`, `upgrade_steps.py:389`; message names the fix but is printed mid-run, 3 times in my measurements, with no `Next:` |
| 3 | `tool-missing` | `shutil.which` on the caller's PATH for git, uv, just, mise, bd, prek (bd and prek only when `.beads` / a prek config exists); each probe is `Context.has` (`model.py:423`) | `<tool> is not on PATH` / `<tool> is pinned in .config/mise.toml` or `is not pinned: add it, a recipe needs it` | mise missing: the one install line; others: `mise install --locked` (pinned) or `pin <tool> in .config/mise.toml` (unpinned) | mise | 3 | agent (mise install: owner) | partly. Probes exist (`init.py:187,209,224`) but only to choose what `apply` writes; direct use prints `sh: just: command not found` (CR 2.1). `uv` missing: the engine cannot start: launcher or script only (row 3b) |
| 3b | `tool-missing` before the engine | same checks, in POSIX sh (the engine cannot run without uv) | same text | same | sh | 3 | agent | partly: `trust-first` (skill) and `workspace-init` run before uv; neither names a missing mise or uv (CR 2.2: raw `env: mise: No such file`) |
| 4 | `mise-untrusted` | `mise trust --show` lists the repo's folder as untrusted (`mise_trust.py:30-43`) | `.config/mise.toml is untrusted: every mise shim (uv, just, bd) refuses` / `trusting runs repo code: the owner's yes` | `ask the owner: mise trust --yes <abs>/.config/mise.toml` | mise | 3 | owner | Y `mise_trust.py:22`, in bare, `apply`, `relay` and 2 of 13 gate steps; the message tells the agent "read it, then run", which is the owner's yes (SKILL §1: "never run for the owner"). Premise questioned: CR 3.3 |
| 5 | `no-upstream` (scratch clone, detached, local origin) | `git rev-parse @{upstream}` fails, or `origin` URL is a local path / absent, or `HEAD` detached | `no upstream to diff against (origin: <url or none>)` / `gate fix, push, bd bootstrap cannot work here` | `git branch --set-upstream-to=origin/<branch>` (only when origin exists), else `none: this clone is a scratch` | git | 0 info | agent | partly `gate_fix.py:36-45` (two different strings: measured "no upstream branch..." in a non-repo, "cannot tell which files changed" in the clone: neither says why) |
| 6 | `worktree-uninitialised` | `git rev-parse --git-dir` != `--git-common-dir` (linked worktree) and the marker `git rev-parse --git-path blueprint-workspace-init` is missing | `new linked worktree of <main>: not initialised` / `uv env, bd db, hooks are per checkout` | `sh .config/blueprint/workspace-init` | sh | 3 | agent | partly. The check exists (`init.py:215`) for beads only; the marker is the script's (`workspace-init:36-43`), silent when missing: it just runs at SessionStart, an agent in a hookless harness (opencode) never learns |
| 7 | `bd-db-missing` / `bd-db-empty` | `.beads/config.yaml` exists and `.beads/embeddeddolt` absent; or `bd list --all --limit 1 --json` has no `"id"` after bootstrap | `bd database missing` or `bd database empty: bootstrap found no refs/dolt/data on origin` / `beads-lint would pass on nothing` | `BD_DISABLE_METRICS=1 bd bootstrap --yes`; if still empty `git ls-remote origin refs/dolt/data` | bd | 3 | agent | partly. `workspace-init:99-103` warns, exit 0; `base.just:34-38` lints 0 beads as pass; audit row `backlog.sync-remote` fails late (CR 3.4, PF first run: 47 s red) |
| 8 | `pin-mismatch` | pinned tag in `[tool.uv.sources]` (read by `upgrade.pending`, `upgrade.py:313`) != `importlib.metadata.version("blueprint")` of the running engine | `running blueprint <X>, repo pins <Y>` / `render and plan are only valid with the pinned engine` | `uv run blueprint` from the repo (its own env) | uv | 3 | agent | partly. `pinned_render.drift` makes bare right (`status.py:100-105`); `gate render --check` is not: measured in `proof5-a`, running engine says "3 difference(s) ... Run `uv run blueprint gate render`" while bare (pinned) says 0 render drift. The suggested command would write the other engine's render |
| 9 | `project-subfolder` | `locate()` returned a project folder != `.` in a repo with more than one project (`projects.py:124-147`) | `in project backend (python-uv) of <repo>` / `the gate and the plan are repo-wide` | `just check` (from anywhere, repo-wide); `blueprint` unchanged | just | info (no exit change) | agent | partly: computed, then dropped by bare (`__main__.py:219`), used by `relay` (`scoped(run(root), project)`). Measured: bare from `backend/` = bare from root, no mention |
| 10 | `shelf` (this repo is the shelf) | `preset.is_shelf` (`preset.py:127`) | `this repo is the shelf: the engine's source and the reference render` / `consumer rules about pins and resolver do not apply` | `just check` | just | info | agent | partly `preset.py:175` only (`this IS the shelf; nothing to compare against`, printed to an agent that asked about a clone: D-2). Bare in the shelf worktree: `State: current`, no mention that it is a linked worktree or the shelf |
| 11 | `not-initialised` (`new`) | no blueprint state file (`config.state_files`), `status.classify` | `no blueprint config here: a new repo` / `<N> files to write, <A> agent rows, <O> owner decisions` | `blueprint apply --approve <digest>` after the owner's answers; stacks none: `declare [profile] stacks in .config/blueprint.toml` | blueprint | 1 | agent, owner rows to owner | Y `status.py:64-71,192-203` |
| 12 | `drifted` (`stale`) | state exists and `writes` or `drift` non-empty (`status.py:64-71`) | `<N> files differ from the render` / `apply writes them` | `blueprint apply --approve <digest>` | blueprint | 1 | agent | Y. Gap QOL Q7: apply's refusals (uncommitted owned files `status.py:274-289`, legacy parts) show only at apply, 50-120 s later |
| 13 | `plan-blocked` | any drift line `_blocked` (`status.py:187-189`) | `blocked: <rows>` / `apply writes the rest meanwhile` | the exact step the row names, then `blueprint` | blueprint | 1 | agent | Y `status.py:192-199` |
| 14 | `plan-agent-rows` | state `failing`, rows with `fixed_by` agent | `<N> rows an agent fixes: <ids first 3>` / `each row prints its fix under Plan` | the first agent row's `remediation` text as a command, or `fix <id>` | per row | 1 | agent | partly `status.py:200-203`: `Next: nothing to write; N failing row(s) are listed under Plan, each for its fixer`: no command, no who |
| 15 | `plan-owner-rows` | rows with `fixed_by` owner | `<N> decisions only the owner can make: <ids>` / `a blanket yes never applies an owner row` | `ask the owner: <id> ...` (the question, with the default) | (none) | 1 | owner | partly: rows listed (`plan.py:groups`), `--json` drops them (488 B), no `who` |
| 16 | `gate-red` | newest `summary.json` of this worktree (`gate_runner/runlog.py:38`) names a step with `status` failed and its `tree` still equals the current tree; stale when the tree moved | `last gate red: <step> (exit N), <seconds>s` / `log: <path>; first failure: <1 line>` | `fix, then just check` (never one step alone: AGENTS.md rule) | just | 1 | agent | partly: gate-runner prints `FAIL NAME (exit N) Ns \| log PATH` and pytest ids when it runs; bare does not know the last gate; no `Next:`; the agent then opens a 7-37 KB log (TW #3) |
| 17 | `no-network` | `MISE_OFFLINE`/`UV_OFFLINE` set (cheap), or an install/sync/bootstrap child failed with a recognised offline string; probe by `git ls-remote --exit-code origin HEAD` only when the next command needs the net, 5 s cap | `offline: <what needs the network>` / `works from cache: <yes/no>` | `retry online: <the command that failed>`; cache warm: `UV_OFFLINE=1 uv sync --locked` | (none) | 3 | agent | N. Raw tool text only (CR 2.2: names the mode, not the fix; `bd bootstrap` against a dead origin exits 0 with an empty tracker) |
| 18 | `current` | state `current`, no failing rows | `nothing to write, no row fails` / `done` | `just check` (the gate; the only done test) | just | 0 | none | Y but bare: `Next: nothing to write` (`status.py:205`): never says what to do after |
| 19 | `wrong-target` | `--repo` given and different from the repo the verb resolved (D-2), or a digest from another repo | `--repo X ignored: this verb used <cwd>` | rerun with `blueprint <verb> --repo X` | blueprint | 4 | agent | N (D-2) |

Not rows (decided out): "audit not run yet" (state `new`/`stale` already covers it), "relay due" (row 18 continues to `blueprint relay`, section 6.3),
"owner asked a question" (not a repo state).

Row 3 vs 3b is the honest limit: the **engine cannot name a missing `uv`, `mise` or `just`** because it is not running. Those rows belong to the two
launchers that already run first: `trust-first` (skill) and `workspace-init` (repo). They are rows of this table for the agent, but their
implementation is a few `command -v` lines in a POSIX script, not Python.

## 4. What each CLI prints today for those situations (measured)

Scratch clone `proof5-a` and an empty non-git folder, engine from this worktree. "B" = bytes. Exit codes are as measured.

| command | situation | stdout/stderr today | exit | B |
|---|---|---|--:|--:|
| `blueprint` (clone root) | drifted: one fix row | `State: stale`, Detected, Plan with a 12-line diff, agent(1), owner(3), `Not run`, `Digest`, `Next: blueprint apply --approve 4b1ae54fb474` | 1 | 1,861 |
| `blueprint --json` | same | 11 keys, no row ids, no who | 1 | 488 |
| `blueprint` from `backend/` | project subfolder | identical to the root run; project not named | 1 | 1,861 |
| `blueprint` in a non-git folder | no-repo | `State: new`, plan to write 3 files, `needs: ... pyproject.toml`, `Next: blueprint apply --approve c4456321...` | 1 | 1,529 |
| `blueprint` in the shelf linked worktree | shelf + worktree | `State: current`, `Next` is null in json; no mention of shelf or worktree | 0 | 488 json |
| `blueprint --repo X apply --approve deadbeef0000` | wrong target (D-2) | audits the cwd, `apply: the plan changed since it was read (you approved deadbeef0000, it is now 0e42826797df); run blueprint and read it again` after 52 s | 2 | 330 |
| `blueprint apply --approve D --repo X` | stale digest | same refusal, right repo; `init: agent-doc templates unavailable: any-knowledge is missing ...` printed first when the env lacks it | 2 | ~400 |
| `blueprint classify --repo X` | any repo / non-repo | `lines: generated 0, edited by hand 0, merged 0, set 55073 (0 recorded files)`; non-repo: same shape with `set 0`, exit 0 | 0 | 77 |
| `blueprint relay --repo X` | no survey | `no docs/blueprint/survey.md: fill the survey (survey.toml) before the relay` (no path to `survey.toml`, no `Next:`) | 1 | 76 |
| `blueprint relay --row nope.x` | unknown row | ``no row nope.x: `blueprint --list` names the rows`` (the literal command costs 21,178 tok, TW #1) | 1 | 49 |
| `blueprint gate guard` | healthy | nothing | 0 | 0 |
| `blueprint gate preset --repo X` | consumer, in sync | `preset-drift: backend matches the shelf preset (or declares every difference)` | 0 | 78 |
| `blueprint gate render --check --repo X` | pin mismatch (row 8) | `render: 3 difference(s) from what the blueprint renders:` + 3 lines + `Run uv run blueprint gate render and commit the result.` | 1 | 512 |
| `blueprint gate blueprint --repo X` | same | the render list, preset line, one size warning | 1 | 3,462 |
| `blueprint gate fix --repo X` | scratch clone | `fix: cannot tell which files changed; nothing touched` | 1 | 54 |
| `blueprint gate fix --repo <non-git>` | no-repo | `fix: no upstream branch to diff against (set one), so every file would count; nothing touched` (wrong cause) | 1 | 94 |
| `blueprint check`, `init`, `where` | retired / unknown verb | argparse usage, `invalid choice` | 2 | ~330 |
| `just check` red (gate-runner) | gate-red | per failed step `FAIL NAME (exit N) Ns \| log PATH` plus pytest ids, `gate FAIL: a b (2 of 13 steps), 142s` (from the docstring `gate_runner/cli.py`; not re-run here) | 1 | ~200 |
| `sh .config/blueprint/workspace-init` untrusted | mise-untrusted | 5 lines naming the file, the why, the fix, `Then re-run`; the best message in the set (CR 2.2) | 3 | ~600 |
| `sh .config/blueprint/workspace-init` mise missing | tool-missing | `env: mise: No such file or directory`, `mise install FAILED after 0s: <command>` (CR 2.2, not re-run) | 1 | ~150 |

Reading the table: exit 2 means "plan changed, nothing written" (apply), "nothing could be checked" (bare, documented) and "argparse usage" at once;
exit 1 means "plan has work", "relay needs a survey", "fix cannot tell", "render differs". Four verbs, no shared meaning.

## 5. Recommended entry shape

### 5.1 Bare `blueprint` becomes situation-first; no new verb

- The first thing bare does is **preflight**: rows 1-9 above, in order, about 50 ms of probes, no audit. If a row matches and blocks (rows 1-8), bare prints
  that situation and **stops**: no audit, no plan. The 11-154 s audit is never started in a place where it cannot give a true answer.
- If preflight passes, bare runs the audit and plan as today, prefixed with the preflight's info lines (rows 9, 10), and **ends with the situation's
  `Next:`** from rows 11-18 (state, rows by who, last gate).
- One more input, the last gate summary, is read here (row 16): bare tells "last gate red" before the agent opens a log.
- The text keeps its present sections for the plan; the new top is four lines:

```
Situation: mise-untrusted
Why: .config/mise.toml is untrusted: every mise shim (uv, just, bd) refuses here
Who: owner
Next: ask the owner: mise trust --yes /abs/path/.config/mise.toml
```

  `Situation:` and `Next:` are fixed prefixes; `Next:` is always the **last** line (grep-able, the shape of today's `status.py:192`); `Who:` is `agent`, `owner`
  or `none`. A plan that has only owner rows prints `Who: owner`, never a command the agent may run.
- **Why not `blueprint where`**: WR 2.2 and .115 retire verbs; a verb the agent must know to type defeats "no reading". A `where` would exist for the case
  bare is too slow (10 s - 2.5 min) for a session hook. That case is real, so the cheap form is a **flag, `--where`** (preflight only, prints the same 4
  lines, never audits, exits per section 5.3). Owner decision D-A: accept one flag, or let bare short-circuit only and accept the audit cost where preflight passes.
- **Every other verb calls the same preflight first**: `apply`, `relay`, `classify`, `gate *` start with `situation.preflight(repo)`; a blocking
  situation prints the 4 lines and exits with its code, before any write. This replaces the five scattered `mise_trust.diagnosis` calls (`__main__.py:237,284,302`,
  `status.py:241,309`) and covers the 11 gate steps that skip it. Gate steps that the justfile runs about a dozen times per `just check` must stay free: preflight for
  `gate *` runs only rows 1, 4 (two probes, 15 ms each) and caches nothing; hooks keep calling `gate hook` directly.
- The hook and the launchers: `workspace-init` (SessionStart) prints `Situation: ...` for rows 3b, 4, 6, 7 in the same four-line form (shell, not Python) so an
  agent that never typed `blueprint` still reads the same words. It stays the one consumer script; grows ~25 lines (see decision D-C).

### 5.2 Machine-readable form (`--json`, schema 1)

Stable, sorted keys, one object, no diff text (a path list instead). Superset of today's keys, so no caller breaks.

```json
{
  "digest": "4b1ae54fb474",
  "engine": {"pinned": "0.43.10", "running": "0.43.13"},
  "exit": 1,
  "next": "blueprint apply --approve 4b1ae54fb474",
  "not_run": "105 pass, 4 fail, 19 not run (17 audit-only, 2 waiver)",
  "project": "backend",
  "repo": "/abs/path",
  "rows": {"agent": ["hooks.entry-is-the-recipe"], "auto": [], "owner": ["layout.service-structure", "stack.hidden-files", "framework.vite.tests"]},
  "schema": 1,
  "situation": "drifted",
  "state": "stale",
  "who": "agent",
  "why": "1 file differs from the render; apply writes it",
  "worktree": {"linked": false, "main": null},
  "writes": ["fix hooks.entry-is-the-recipe [88946b99]"]
}
```

- `situation`: one id from section 3 (closed set, a test asserts every id has a row and a scenario). `next`: the command string or `null`; `who` says whether the
  agent may run it. `why`: <= 140 characters. Preflight-only output (`--where`, or a blocked run) omits `digest`, `rows`, `not_run`, `writes`.
- `rows` carries ids only (fixer groups); more than 40 ids per group become `{"count": N, "first": [10 ids]}`.
- Today's `detected` array stays (it is 4-6 lines); `engine.pinned` is null for a repo that pins none.

### 5.3 Exit codes (one table, every verb; aligns with QOL Q4)

| code | meaning | situations |
|--:|---|---|
| 0 | nothing to do, nothing fails | 18 `current`; row 5/9/10 info lines alone never change the code |
| 1 | work pending: a plan to apply, rows to fix, a red gate | 11-16 |
| 2 | could not check (never a pass) | audit rows `not checked` only (bare's documented 2, unchanged) |
| 3 | the place or the machine must change first: no repo, tool missing, untrusted, db missing, offline, engine env, pin mismatch, new worktree | 1-4, 6-8, 17 |
| 4 | a guard refused: plan changed since the digest, uncommitted owned files, wrong target | 12 (apply), 19 |

Today `apply` returns 2 for "refused" (`status.py:318,327`): moves to 4 (QOL D9; a caller grepping rc=2 must be checked first: SKILL and PF name rc 2 as bare's "could not
check"). argparse usage errors also exit 2: set `parser.exit` to 64 for a usage error so 2 stays unambiguous (owner decision D-B).

### 5.4 Size budget per output (tokens = bytes / 4)

| output | today | budget | note |
|---|--:|--:|---|
| blocked preflight text (rows 1-8) | 1,529 B (no-repo case) | <= 400 B (100 tok) | 4 lines; no plan |
| `--where` text | n/a | <= 400 B (100 tok) | same |
| `--where --json` | n/a | <= 600 B (150 tok) | no rows |
| bare text, plan present | 1,861 B (465 tok) | <= 2,048 B (512 tok) | the Plan diff is capped at 20 lines per fix, then `... N more lines: blueprint --diff <id>`; the owner-row text is the first sentence only, full text from `--list <id>` (TW #1) |
| bare `--json` | 488 B (122 tok) | <= 1,500 B (375 tok) typical, <= 4 KB hard | rows as ids; replaces today's need to run both forms (QOL Q6, saves ~340 tok) |
| one `Situation/Why/Who/Next` header | n/a | 4 lines, <= 300 B | a test asserts it |
| `workspace-init` diagnosis (shell) | ~600 B | <= 600 B, same 4 lines + one `Fix:` line | exists already for trust |

A blocked run costs about 100 tokens where today a wrong or empty plan costs 465 tokens plus the retries; the plan itself stays about 500 tokens. The
saving is retries and wrong turns (QOL Q8: one retry, 500-2,000 tok per error), not the happy path, which is already compact.

## 6. Reconciliation with open beads and existing evidence

| item | relation | decision for this design |
|---|---|---|
| .115 one adaptive command pair (bare reads, apply writes; retire `init`, `check`, `plan`, `upgrade`, `relay` as separate verbs) | this design is its read-only half made precise: bare = preflight + plan + `Next:`; `apply` stays the one writer | .115 owns the verb set; this doc owns the **situation set and the output contract** (sections 3, 5). Nothing here adds a verb; one optional flag `--where` (D-A) |
| QOL Q4 (one exit table) | same table, same numbers | adopt section 5.3 as Q4's content; apply 2 -> 4 is D9 there |
| QOL Q6 (`--json` complete, `schema`) | this doc defines the shape Q6 asked for (adds `situation`, `who`, `why`, `engine`) | one implementation: Q6 = section 5.2 |
| QOL Q7 (bare predicts apply's refusal) | row 12 gap | same change: preflight-class check "uncommitted owned files / legacy parts" feeds `plan-blocked` with exit 4 on apply |
| QOL Q8 (every error ends with `Next:`) | the 4-line header is the helper Q8 asks for | one helper `situation.fail(...)`, used by relay, friction-bead, gate fix, gate red |
| QOL S1 (`workspace-init --check` as the doctor) | rows 3b, 6, 7 are S1's probes | S1 ships the shell side of rows 3b, 4, 6, 7; do not write a second probe set in Python for the same checks. `just doctor` calls `workspace-init --check` |
| QOL Q3, WR F1/F2/F5 (clean-room defects) | rows 3, 3b, 7 are their message bodies | adopt their texts (install line, `pin <tool> in .config/mise.toml`, `git ls-remote origin refs/dolt/data`) as the `Next:` of rows 3 and 7 |
| QOL S2 / WR F4 (runbooks name retired verbs) | `blueprint where`/`check`/`init` all `invalid choice` | docs row first (S), independent of this design |
| .114 (static session pointer replacing `bd prime`) | the SessionStart output could carry the 4-line situation; one hook output instead of two | park until D5; do not block |
| `docs/missions/blueprint-next/cli-design.md` | "State is read from the repo, never chosen" is this design's principle | extend `State` (3 values) with `Situation` (19 values); `State` stays |

## 7. Scenario test per row, and what the fixture needs

Style: one line each, Gherkin-shaped, plain pytest (the shelf rule: Gherkin only where steps are shared; this set shares one step, `blueprint prints
Situation X`, so a small `situation_steps` helper is worth it). The common assertions on every row: stdout is <= the section 5.4 budget; the
last line starts with `Next:`; `--json` has `situation`, `next`, `who`, `schema`; the exit code is the row's.

Fixture base: the existing `repo` fixture (`tests/conftest.py:15`, autouse mise trust at `:19`) plus these builders (new, small, in a `situation_support.py`):
`bare_dir()` (tmp folder, no git), `git_repo()` (init, one commit, a stack file), `linked_worktree(of)` (`git worktree add`), `with_state()` (a
`.config/blueprint.toml`), `with_beads(db=missing|empty|ok)`, `fake_bin(path, only=[...])` (a PATH dir holding only named symlinks, the CR runner's idea),
`fake_mise(untrusted=True)` (a stub `mise` script answering `trust --show`), `gate_summary(step, status, tree)` (writes a `summary.json`), `pin(tag)` and
`engine_version(v)` (monkeypatch `importlib.metadata.version`).

| # | scenario (Given / When / Then) | fixture beyond the base |
|--:|---|---|
| 1 | Given a folder with no git, When `blueprint`, Then situation `no-repo`, exit 3, no `apply` in output | `bare_dir()` |
| 2 | Given an env where `any-knowledge` cannot import, When `blueprint`, Then `engine-env-incomplete`, `Next: uv sync --locked && uv run blueprint`, printed once at the top | monkeypatch import of `any_knowledge` to raise |
| 3 | Given a PATH holding no `just`, When `blueprint --where`, Then `tool-missing`, text names `just`, exit 3 | `fake_bin(only=[git,uv,mise])` |
| 3b | Given a PATH with no `mise`, When `sh workspace-init --check`, Then stderr is the 4-line form with the mise install line, exit 3 | `fake_bin`, a shell test (CR already owns the matrix runner) |
| 4 | Given an untrusted mise config, When `blueprint`, `blueprint apply --approve x` and `blueprint gate render`, Then each prints `Situation: mise-untrusted`, `Who: owner`, exit 3, nothing written | `fake_mise(untrusted=True)` |
| 5 | Given a clone with `origin` a local path and no upstream, When `blueprint`, Then an info line `no-upstream` and `gate fix` says the same cause | `git_repo()` with `remote add origin ./x` |
| 6 | Given a linked worktree with no marker, When `blueprint --where`, Then `worktree-uninitialised`, `Next: sh .config/blueprint/workspace-init`, exit 3; after the script, `--where` is silent on it | `linked_worktree()` |
| 7 | Given `.beads/config.yaml` and no `embeddeddolt`, Then `bd-db-missing`; given a bootstrap that found no remote data, Then `bd-db-empty` with `git ls-remote origin refs/dolt/data` | `with_beads(db=missing)`, `with_beads(db=empty)`, a `bd` stub printing `[]` |
| 8 | Given a repo pinning `blueprint-v0.43.10` and a running engine `0.43.13`, When `blueprint gate render --check`, Then `pin-mismatch` instead of "Run `uv run blueprint gate render`", exit 3 | `pin()`, `engine_version()` |
| 9 | Given two projects and cwd in `backend/`, When `blueprint`, Then an info line `in project backend (python-uv)` and the plan is unchanged | two-project repo (exists: `projects` tests) |
| 10 | Given the shelf's own markers (`preset.is_shelf`), When `blueprint`, Then an info line `this repo is the shelf`, `Next: just check` | the shelf marker fixture used by preset tests |
| 11 | Given a git repo with a manifest and no blueprint config, When `blueprint`, Then `not-initialised`, `Next: blueprint apply --approve <digest>`, exit 1 | `git_repo()` |
| 12 | Given a repo whose render differs, When `blueprint`, Then `drifted` with the digest; and with an uncommitted owned file, Then `plan-blocked` names the file and no digest, exit 1 (apply: exit 4) | `with_state()`, one dirty owned file |
| 13 | Given a legacy part with no git copy, Then `plan-blocked`, `Next` is the row's step, and the digest excludes it (today's test) | exists: `test_apply_plan.py` shape |
| 14 | Given only agent rows failing, Then `Who: agent`, `Next` is the first row's fix command, exit 1 | a repo with one failing agent row |
| 15 | Given only owner rows failing, Then `Who: owner`, `Next: ask the owner: <ids>`, and the JSON `rows.owner` lists them | a repo with `layout.service-structure` failing |
| 16 | Given a `summary.json` with a failed step on the current tree, When `blueprint`, Then `gate-red` names the step and `Next: fix, then just check`; on a moved tree it says `last gate red, tree changed` and no excerpt | `gate_summary()` |
| 17 | Given `UV_OFFLINE=1` and a repo needing `uv sync`, When `blueprint --where`, Then `no-network`, `Next` is `UV_OFFLINE=1 uv sync --locked` or `retry online` | env var only |
| 18 | Given a converged repo, When `blueprint`, Then `current`, exit 0, `Next: just check` | a fully applied fixture (exists: apply tests) |
| 19 | Given `blueprint --repo A apply --approve D` run from folder B, Then the verb acts on A (or refuses with exit 4 naming both), never silently on B | two repos, cwd = B |
| all | Given every id of section 3, Then a scenario and a row in the closed set exist; given every refusal text in the engine, Then it ends `Next:` (QOL Q8's grep test) | a registry of situations |

Cost of the fixture work: S for the builders (all are 5-15 lines of `subprocess` or monkeypatch); the only new infrastructure is `fake_mise` and the
`fake_bin` PATH dir, which CR already built outside the repo (`scratchpad/cr/run.sh`, not committed) and could be promoted.

## 8. Cost per row, implementation order, conflicts

| row | work | cost | tag | quick win? |
|---|---|:-:|---|---|
| 19 (D-2) one `--repo` for every verb | shared parent parser | S | **defect** | yes: a wrong-repo write is the worst failure here |
| 1 (D-1) no-repo stops | preflight row; `locate` returns a flag | S | **defect** | yes |
| 4 trust everywhere | move `mise_trust.diagnosis` into preflight; the 11 other gate steps get it | S | defect (gate steps print raw mise errors) | yes |
| 18 `current` names `just check` | one string in `_next` | S | feature | yes (S, trivial) |
| 14/15 name the fixer and the command | `_next` branch for failing: who + first command | S | feature | yes |
| 5 no-upstream cause | one function, three strings in `gate_fix.py` | S | defect (wrong message measured) | yes |
| 9 project-subfolder line | `__main__.py:219` keeps the second value, prints it | S | feature | |
| 10 shelf line, 2 worktree line | reuse `preset.is_shelf`, `init._linked_worktree` | S | feature | |
| `Situation/Why/Who/Next` header + `situation.py` + `--json` schema 1 | the contract: dataclass, ordered rule list, one printer | M | feature | the spine; everything else is a row in it |
| 3 tool-missing (engine side) | `Context.has` over six names, texts from CR | S | defect (CR 3.1, 3.2) | |
| 3b, 6, 7 shell side | `workspace-init --check` (QOL S1) | M | defect/feature | needs D-C |
| 8 pin-mismatch | compare pin to `importlib.metadata`; `gate render --check` uses it | M | defect (conflicting messages measured) | |
| 12 predict apply's refusal | cheap checks callable without writing (QOL Q7) | M | defect-class | |
| 16 gate-red from `summary.json` | read the worktree-latest file, tree key, one excerpt line | M | feature (QOL Q2 shares the excerpt) | |
| 17 no-network | env flags (S) + classify known failure strings (M) | M | feature | last: no measured pain beyond CR 2.2 |
| exit table 2 -> 4 for apply, usage -> 64 | table plus test over every verb | S + a caller sweep | feature | owner decision D-B |

Order: (1) D-2 `--repo`; (2) D-1 no-repo and trust in preflight; (3) the five S rows (18, 14, 15, 5, 3) with the `Next:` helper; (4) the header and
`--json` schema 1 (the contract; rows 9, 10, 2 ride on it); (5) shell-side rows 3b, 6, 7 with S1; (6) 8, 12, 16; (7) 17 and the exit-table change last (the
only change that can break a caller).

Conflicts, stated:

- **Consumer scripts** (CS wants fewer lines): rows 3b, 6, 7 add ~25 lines to `workspace-init` (111 lines today). Alternative: the engine does them and the
  script stays at its present size, but then a missing uv or mise stays raw (the engine cannot run). WR's resolution (+6 lines now) is too small for rows 6 and 7; D-C.
- **Pin bump turns consumers red** (WR D7): row 3 flags unpinned tools a recipe uses; every consumer green only on the owner's machine fails until pinned.
- **Exit 2 -> 4 for apply**: breaks any caller reading rc=2 (SKILL, PF notes). Grep first.
- **Preflight cost on gate steps**: 13 gate steps x two probes of 15 ms is 0.4 s of added process time per `just check`; measure before shipping (Defender file-open cost note in memory: count opens).
- **A CLI that decides what is next can be wrong**: a wrong `Next:` is worse than none. Every row's detection is an exact check, not a guess; a row with no
  exact signal (17 beyond env flags) prints `Situation: unknown` with the raw cause rather than an invented command.
- **A situation list is closed**: a 20th situation needs a row, a scenario and a budget line, or it does not ship. This is the same discipline as checkpoints.

## 9. Owner decisions

| id | decision | recommended |
|---|---|---|
| D-A | one flag `--where` (preflight only, no audit, for session hooks and cheap polls), or bare short-circuit only | yes, one flag: the audit takes 10-154 s, no verb |
| D-B | exit table: apply refused 2 -> 4, usage error 2 -> 64 (QOL D9) | yes; grep rc=2 callers first |
| D-C | how much `workspace-init` may grow for rows 3b, 6, 7 (QOL D11 said ~30 lines) | accept up to ~30 lines; one script, one place that knows the order |
| D-E | should a CLI ever run a fix on its own, e.g. `mise install`, `bd bootstrap`, `workspace-init`? | **no, default and recommended.** The CLI prints the command; the agent runs it. Only `apply --approve <digest>` writes, because the digest is the consent. The one acceptable exception is `workspace-init`, which already runs unasked at SessionStart and is idempotent; nothing else. Trust (`mise trust`) is never run by a tool or an agent: owner's yes |
| D-F | situation ids are public API (closed set, `schema: 1`, changes need a bump) | yes |
| D-G | the cut-off: D-2, D-1, row 4, row 5 and row 3 as defects (measured here); the rest as features needing the exception | yes to defects, features one by one (WR D1) |
| D-H | `Who: owner` rows: does an agent print the question to the owner itself, or does blueprint print the question text? | blueprint prints the question and the default (SKILL §2 asks for "recommended answer" per question already) |

## 10. Rejected

| proposal | verdict | why |
|---|---|---|
| `blueprint where` / `blueprint doctor` verb | rejected | WR 2.2, .115 retire verbs; the agent would have to know to type it. Bare does it; `--where` is the cheap form |
| a CLI that auto-fixes what it detects (install mise, trust, bootstrap) | rejected (D-E) | trust runs repo code; installs are the owner's machine; an unattended fix is how a wrong-repo write happens (D-2) |
| a daemon or cache of the situation | rejected | preflight is 50 ms; a cache can be stale, files are truth (constitution) |
| a `situation` field per audit row | rejected | rows already carry `fixed_by`; the situation is a property of the place, not of a checkpoint |
| guessing the next command from history or git log | rejected | not an exact signal; see conflicts |
| detecting "AI vs human" caller | rejected | one output serves both: 4 lines a human can skim, a last line an agent can grep; QOL puts humans in .178 |

## 11. Not measured, said plainly

- Gate-red output (`just check` red) was read from the docstring of `gate_runner/cli.py`, not run; `summary.json`'s field names are from `runlog.py:82-147`, the per-step `tree` key for row 16 was not confirmed (the doc says the file "says per step why it ran or was skipped", the tree key is the receipt's).
- Rows 3b, 7 and 17 rest on CR's measurements (clean-room runs), not re-run here; `workspace-init` was read, not executed.
- `pin-mismatch` was inferred from the contradiction measured (running engine says 3 differences, bare says 0); the running engine's version string was not read.
- Linked-worktree behaviour was measured only in this worktree (bare: `current`, no mention). A worktree with no marker was not built.
- No transcript was read to count how often an agent hits each situation; frequency is unknown, ranking above is by cost-to-fix and measured harm.
- Preflight overhead per gate step (0.4 s estimate) is arithmetic, not a measurement.
