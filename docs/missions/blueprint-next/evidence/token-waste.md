# Token waste: what an agent burns using blueprint, onboarded repos and the CLIs (shelf-nbmm.176)

Date 2026-12-20. Engine: shelf origin/main 8238a0fa (`uv run --offline --project packages/blueprint blueprint --repo <clone>`).
Consumer scratch clone: `proof5-a` (fda-docs-agent copy, stale, 13 changed files). The real repo was not touched.

**Token = bytes / 4.** An estimate, not a tokenizer count; JSON, code and tables run higher, prose lower. Every row shows its
bytes so a reader can redo it. "Per task" = one onboarding / audit session in a consumer: skill invoked once and resumed once
(one compaction), 1 red gate, no authoring. Output tokens (what the agent writes) cost more than input; rows flag them.

## 1. Measured surfaces

| surface | bytes | est. tok | per typical task | who pays | note |
|---|---|---|---|---|---|
| `blueprint` (bare, plan) | 1,861 out + 510 err | 465 + 128 | 3-4 | on demand | 17 s; stderr is mostly uv venv-creation noise |
| `blueprint --json` | 488 | 122 | 0-1 | on demand | drops the agent and owner rows, the diff and the Not-run counts: lossy, not a cheap bare |
| `blueprint --audit` | 2,629 out + 1,513 err | 657 + 378 | 1 (+ concern re-runs) | on demand | **591 s wall**; stderr = 11 "still running Ns" heartbeat lines |
| `blueprint --audit --write` | not run (writes `.config/blueprint/reports/`) | ~660 (assumed = audit) | 1, then README re-read | on demand | unmeasured: wrote nothing by protocol |
| `blueprint --list` (no prefix) | **84,712** | **21,178** | 0-1 | on demand | 232 lines, one line up to 2,415 B; ids alone = 5,325 B |
| `blueprint --list agents.` | 1,561 | 390 | 0-1 | on demand | the prefix form works; the skill never says "always pass a prefix" |
| `blueprint --help` | 2,464 | 616 | 0-1 | on demand | fine |
| `blueprint classify` (unapplied clone) | 78 | 20 | 0-1 | on demand | fine |
| `blueprint relay` (no survey) | 76 | 19 | 1 | on demand | good error: names the file and the fix |
| `blueprint gate render --check` | 512 | 128 | 0-2 | on demand | names files and the fix |
| `just --list` | 4,371 (33 lines, max 330 B) | 1,093 | 1-2 | on demand, allowlisted | cut at 60 chars = 1,759 B |
| `workspace-init` (SessionStart) | 0 out, 1,743 err | 0 (435 if stderr reached context) | every session | every session (6.6 s) | mise prints 10 "already installed" lines; assumed not in context on exit 0 (not verified here) |
| `bd prime --hook-json` (SessionStart) | 5,513 (+333 err) | 1,378 | session start + every compaction | **every session** | text says "Use `bd remember`", "do NOT use MEMORY.md"; shelf AGENTS.md says the opposite for `bd remember` |
| green `just check` | ~40 (`gate ok: N steps (k skipped), 106s`) | ~10 | 1-2 | every task | the cheap path; fine |
| red `just check` | ~200 (FAIL line + log path + summary), pytest ids ride along | ~50 | 1 | every red | then the log read, below |
| gate logs of the green run (on disk) | test 37,532; lint 7,976; blueprint 2,155; arch 1,557; 14 others < 700 | 9,383; 1,994; 539; 389 | read only on red | on red | `blueprint.log` is 2,155 B, of which 6 identical "not checked: no standard yet" lines and 4 waiver warnings are boilerplate |
| `.claude/settings.json` consumer | 1,196 | 299 | 0 (config, not context) | - | hooks + allowlist |
| `.claude/settings.json` shelf | 1,370 | 342 | 0 | - | adds the `mattpocock-skills` plugin |
| plugin skill descriptions (mattpocock, 11 skills) | ~1,700 (estimated from this session's skill list) | ~425 | every session | every session | estimate, not measured |
| blueprint skill description | 0 listed | 0 | - | - | `disable-model-invocation: true`: costs nothing until `/blueprint` |

Always-in-context per session start, an onboarded consumer (shelf as the reference render):

| item | bytes | est. tok | repeats |
|---|---|---|---|
| AGENTS.md (shelf 8,450; consumer proof5-a 6,336 without the managed block, +2,029 with it) | 8,450 | 2,113 | once (system context) |
| of which managed block (read-trigger table + gate rules) | 2,029 | 507 | - |
| `bd prime` additionalContext | 5,513 | 1,378 | + once per compaction/clear |
| plugin skill list | ~1,700 | ~425 | once |
| **session start total** | **~15,700** | **~3,900** | bd prime again per compaction (+1,378) |

On trigger, `docs/agents/*.md` (11 files, 21,749 B = 5,437 tok in total). A typical code task reads constitution + working-with-agents
+ gate + testing + python + issue-tracker = 15,801 B = **3,950 tok**. Shelf only, "Read in this order": doctrine 9,717 + constitution
22,317 + CONTEXT 7,019 = **39,053 B = 9,763 tok** before the first edit.

The blueprint skill: SKILL.md 9,615 B = 2,404 tok per invoke or resume (x2 = 4,808). Of it Gotchas = 2,045 B, §5 = 713, §6 = 640. Not
read by an onboarding task: `agentic-delivery.md` 12,106 B (on request), `docs/skill-authoring.md` 17,491 B (authoring only),
`packages/blueprint/README.md` 26,257 B, `survey.toml` 3,319 B (copied to `docs/blueprint/survey.md` at run end).

## 2. Repeated work and error round trips (evidence docs)

| event | source | cost |
|---|---|---|
| bare `blueprint` inside an untrusted-mise clone: raw `mise ERROR`, no blueprint text, rc 1 | proof-fda-docs-agent, proof-ogy, a2kay-upgrade | 1 wasted call + 1 retry from outside the clone; `trust-first` now diagnoses it (exit 3, one line) |
| `apply` refused (legacy parts, "cannot tell an edit from an update"), nothing written | proof-ogy (2:01 min before the refusal), proof-fda (50 s, 27 s) | 2-3 applies + 2-3 re-reads of the same plan (1,861 B each) = ~1,100 tok and 100-240 s, zero progress |
| digest hidden when rows were blocked | proof-fda (first run) | 1 extra `--json` call; fixed since (bare prints `Digest:` in the re-run) |
| `just check` red on a fresh clone at `beads-lint` (bd not bootstrapped) before any real step | proof-fda step 5 | 47 s + a log read; `workspace-init` now exists |
| audit run inside the tool timeout | this session: 591 s audit, 120 s tool limit | 1 timeout + 5 poll turns; each turn re-bills the whole context (token cost = context size x turns, not bytes) |
| the audit table delivered three times | SKILL §2 (read README + `--audit`) and §4 (reply = `blueprint --audit` as printed) | stdout 2,629 B x 3 = 7,887 B + heartbeat 1,513 B = **2,350 tok**; the chat copy is output tokens |

## 3. Top 10 wastes, ranked by tokens per task

Saving = baseline minus the cheaper form, both measured or computed from measured bytes.

| # | waste | baseline (measured) | tokens | cheaper form | saving |
|---|---|---|---|---|---|
| 1 | `blueprint --list` with no prefix (SKILL §1 sends agents to it) | 84,712 B | 21,178 | no-arg prints ids + one-line concern index (5,325 B, 11 concerns); statements only with a prefix; the 2,415 B line wraps at ~200 | ~19,800 per use |
| 2 | Shelf "Read in this order": doctrine + constitution + CONTEXT before any work (shelf-only) | 39,053 B | 9,763 | AGENTS.md already holds the load-bearing rules; make the three "read when you touch X" rows | up to ~7,000 per shelf session (only if sessions obey it today: unmeasured) |
| 3 | Red gate: agent opens the whole step log | `test.log` 37,532 B, `frontend::lint.log` 7,976 B (green-run logs; a red log differs) | 9,383 | the red summary carries the first failure excerpt (cap 40 lines) for every runner, not only pytest ids | ~8,800 per red (baseline caveat: green-run log size) |
| 4 | SKILL.md loaded whole at invoke and again at resume | 9,615 B x 2 | 4,808 | Gotchas + §5 + §6 (2,698 B) into a reference file read when the run reaches them | ~1,350 per task (x2 loads) |
| 5 | `docs/agents` read set per code task, three copies of the gate rules (AGENTS block, `gate.md`, `writing-for-agents.md` quote) and two of the clone steps (`gate.md`, `working-with-agents.md`) | 15,801 B | 3,950 | state each rule once; the other files link. Not measured: the exact duplicate bytes, estimate 1-1.5 KB | ~300 per task: small, honest |
| 6 | `bd prime` hook, per session and per compaction, partly contradicting AGENTS.md (`bd remember`, MEMORY.md, TodoWrite) | 5,513 B x 2 | 2,756 | replace the hook command with a static ~800 B pointer the blueprint renders (claim, close, `bd ready`); AGENTS already covers the rest | ~2,300 per task with one compaction |
| 7 | Audit table x3 + heartbeat | 7,887 + 1,513 B | 2,350 | `--audit --write` prints one line (counts + report path) and the README holds the table; heartbeat = one line "running, ~10 min" | ~1,700 |
| 8 | `just --list` long doc comments | 4,371 B x 2 | 2,186 | first sentence, max ~60 chars per recipe doc (1,759 B) | ~1,300 for two reads |
| 9 | Survey: copy `survey.toml` to `survey.md`, fill, then relay | 3,319 B read + ~3,319 B written | 1,660 | `blueprint survey` writes the skeleton; the agent fills answers only (or relay reads the toml answers) | ~800 |
| 10 | Refused-apply retries + `--json` that hides rows | ~4,400 B re-read plans; json 1,373 B hidden | ~1,100 + 340 per run | `apply --check` (dry, seconds) that says "blocked: <rows>" before the 2 min run; `--brief` = state + row ids + digest (~500 B) instead of a lossy json | ~1,100 per refused loop |

Not ranked: AGENTS.md itself (2,113 tok every session) is the cost of context, not waste. The managed block inside it (507 tok)
duplicates the table in `docs/agents` reads; candidate: shrink the block to the table only.

Slow-run waste not in tokens: the audit takes 591 s (clone + `just check` twice inside), so 5-6 poll turns; the skill never says
"run it in the background". Cheaper: the skill and the first stderr line say so; one blocking background call = 1 turn.

## 4. Candidate beads (proposed, not filed)

| id | bead | acceptance (measured baseline) |
|---|---|---|
| A | `blueprint --list` default = ids + concern index; statements need a prefix | no-arg output <= 6 KB (now 84,712 B); SKILL §1 names the prefix form |
| B | Red gate prints the first failure excerpt for every step kind | a red run's chat output <= 2 KB without opening a log (now 200 B + a 7-37 KB log read) |
| C | Shelf AGENTS.md: doctrine, constitution, CONTEXT become on-trigger rows | "Read in this order" block <= 1 KB (now 39,053 B behind it) |
| D | Render the SessionStart hook as a static pointer, not `bd prime` | hook context <= 1 KB (now 5,513 B, x2 with compaction) |
| E | SKILL.md: split rarely used sections into a reference | SKILL.md <= 6.5 KB (now 9,615 B) |
| F | `--audit --write`: one-line stdout, one heartbeat line, background hint | stdout+stderr <= 300 B (now 4,142 B) |
| G | `blueprint --brief` and `apply --check` (preflight) | `--brief` <= 600 B with all rows' ids; a blocked apply answers in < 10 s (now 50-120 s) |
| H | `just --list` doc comments capped at one short line | `just --list` <= 2 KB (now 4,371 B) |
| I | `blueprint survey` writes the skeleton | no agent copy of `survey.toml` (3,319 B) |
| J | gate `blueprint.log`: print each waiver warning and each "no standard yet" once, as a count | `blueprint.log` <= 1 KB (now 2,155 B) |

## 5. Unmeasured, said plainly

- `--audit --write` report README size (writes into the clone; the protocol forbade it).
- A red gate's real log: the clone's only run is green; sizes of green logs stand in.
- Whether SessionStart stderr (`workspace-init`, 1,743 B) reaches the model: assumed not on exit 0.
- Plugin skill list size (~1,700 B) is estimated from this session's listing.
- How often agents follow the shelf's "Read in this order": no transcript counted.
- Cache effects: bytes/4 ignores prompt caching, which makes always-in-context text cheaper per re-read than on-demand text.
