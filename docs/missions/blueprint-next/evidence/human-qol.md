# Human quality of life: what makes the one owner faster and less tired (shelf-nbmm.178)

Written 2026-12-20. Research and design only: no code changed, no bead filed. Every bead marked NEW is a candidate for the owner's word.
Question (owner, epic comment 2026-12-20): quality-of-life features for humans, after the agent-first list. The human is one person who
decides, reads plans and digests, answers owner rows, watches long gates, and is often tired or short on time.

## 0. Sources, rules

- On main: CR `clean-room.md`, CS `consumer-scripts.md`, TW `token-waste.md`, PF `proof-fda-docs-agent.md`.
- Not on main yet, read from sibling worktrees: WR `workflow-reassessment.md` (.173), AQ `agent-qol.md` (.177; its Q/S ids and the D-numbers it adds may move),
  OD `owner-decisions.md` (45 cards, 734 lines, 55,482 B, from the `intelligent-cray-114a61` worktree).
- Measured here, 2026-12-20, read-only: the task-loop ask store (`~/.config/task-loop/ask-ledger.jsonl`, `asks/*.json`, `tl ask --help`,
  `tl wait --help`, `tl worktrees` in `tl --help`), `git worktree list` (57 lines, one is the main checkout), `tl dash status` (DOWN at read time).
- Cost: S <= 1 day, M 2-4 days, L > 4 days; reading-based estimates, nothing built. Tokens are not the unit here: the unit is owner minutes
  and owner turns. No owner-time measurement exists; where a number is about the owner it is a count of things he had to read or answer.
- A feature enters only with a cited problem. Others are in section 7 (rejected).
- Cut-off (WR section 4; OD D28): after the `.5` proof only defects qualify. Each feature is tagged **defect** or **feature**; features need the owner's exception.
- Scope boundary, said first: the ask inbox, the dashboard and the worktree sweeper are task-loop, a plugin outside this repo
  (`~/.claude/plugins/cache/iorlas-marketplace/iorlas-task-loop`). Features that live there are marked **task-loop**; shelf can only file the request.

## 1. What the run gave the owner to read, answer and wait for

| friction | measured | cite |
|---|---|---|
| decision backlog | 45 cards (D1-D29 plus N1-N7, with sub-cards), 734 lines, 55,482 B (~13,900 tok), one pass; the summary table alone is 6,182 B | OD header, Summary |
| "what does yes take" | OD needs a paragraph to say it: yes is safe on AGREE; on DISAGREE it takes the agent's option over the owner's pick; on D19 and D24 it adds conditions. 4 tags (AGREE, DISAGREE, NO PICK, NEW) | OD "Batch answers" |
| undefined words | OD opens with a 8-term glossary the owner needed before the first card (row, audit-only row, override/waiver, pinned engine, clean clone, digest, provisional/evidenced, shim); cards also use `unproven-standard`, `agent rows`, `owner rows` | OD "Words used"; PF; WR 1.1 #4 |
| owner rows that wait forever | 3 owner rows after every apply in every proof run (`layout.service-structure`, `stack.hidden-files`, `framework.vite.tests`); "an owner row has no deadline or default recorded outside chat"; 25 task-loop asks still open, aged 45-58 days; 13 of 33 raised asks ever answered (0.5 to 32 h, median ~5 h) | WR 1.1 #4; PF; ask store |
| expiry cliff | fda's 12 exceptions all expire 2027-01-31, 42 days out; all are `decided_by = "agent"` and fail `layout.exceptions-confirmed` until the owner says yes | OD D7, N5 |
| waiting on long runs, no signal | gate 106 s (TW) to 241 s (PF run 4); apply 636 to 1,379 s; audit 591 s with 11 identical "still running Ns" lines; tool limit 120 s; the shelf gate waited 26 s on an unrelated lease with no message that said whose | WR 1.1 #5, #9; TW rows audit and section 2; CR 0; GT |
| repeated notifications | 14 of 33 raised asks share one key (`no_progress:failed same times way`); only 18 carry a non-empty `similar` list; the same 5 defects are reported in 2-3 of CR/CS/TW/PF | ask ledger; WR 2.1 |
| worktrees pile up | 57 listed now (50 with a branch at OD time; 38 fully merged); rule exists (ADR 0009, 0019) and is not followed; `tl worktrees clean` already removes owned merged clean ones | OD D22; `tl --help` |
| decisions that exist in one worktree only | Run 5 evidence and OD itself uncommitted in one worktree; a reboot or sweep loses both | OD N6 |
| dashboard | `tl dash` serves 127.0.0.1:3100 (the owner's board); DOWN at read time. No evidence in this run of what the owner read there, so no dashboard feature is ranked | `tl dash status` |
| owner's own rules about reading | CLAUDE.md: terse, verdict first, "Asking for a decision -> full context: what, why, tradeoff. Never a bare id plus go look it up"; when tired, shortest answer, verdict first | `~/.claude/CLAUDE.md` |

## 2. The decision flow (Feature H1), designed as a feature

### 2.1 What exists, what is missing

Exists: `tl ask list|show|answer|withdraw|age` in task-loop. An ask is a JSON file with `decision`, `tried`, `options[]` (each with `label`,
`consequence`, `cost`, `recommended`), `status`, and `tl ask answer --option N | --confirm | --verdict confirm|work|decline`; every event is
appended to `ask-ledger.jsonl`; `tl wait --any` returns when an ask opens. That is the one-word-answer machinery for **bead stuck states**.

Missing, from the evidence: a **cross-bead decision pass** (the 45 cards were a hand-written Markdown file; its answers are told to be "recorded verbatim in
the bead, by the session that hears it", i.e. manual), a **batch yes that cannot mean two things**, and **re-surfacing**: 25 asks sit open 45-58 days and nothing
raised them again.

### 2.2 Proposed shape (one page, one word each, one recorder)

A decision card is a record, not prose. Same fields as an ask option set, so one reader serves both:

| field | rule | evidence for the rule |
|---|---|---|
| `id` + `title` | title <= 8 plain words stating the choice ("Delete the settings-base shim now?"), never a bare id | CLAUDE.md; OD cards titled by row id (`D1 fda-docs-agent row layout.service-structure`) |
| `context` | <= 5 bullets; every term from CONTEXT.md or the card's own gloss | OD glossary of 8 terms |
| `options` | 2-4 lettered; each with one-line consequence, cost, reversible yes/no | ask `options[]` already has consequence and cost |
| `selected` + `why` | the agent's recommendation and <= 3 lines of reasons | OD "SELECTED/WHY" |
| `tag` | `agree` (the agent holds the owner's earlier pick), `differ` (the agent disagrees), `new`, `nopick` | OD tags |
| `batch_safe` | true only if: `tag` = agree or nopick, selected option reversible, no added condition, no blast outside one repo | derived, not hand-set (see below) |
| `unblocks` | bead ids the answer releases | OD N3: "agents can do no more" was false; the owner wants backlog for agents before he leaves |
| `asked` / `age` | date raised; shown as days | ask store: 25 open at 45-58 days |

Page layout, the only thing the owner reads first (<= 6 KB, the size OD's summary already is):

```
Decisions waiting: 45 | batch-safe: 21 | need your eyes: 24 | oldest: 12 days
  id  title                                   pick  tag     reversible  unblocks
  D11 Close per-file test selection?          yes   agree   yes         .81
  D1  Fix the row, then move 3 files?         A     differ  no          .64 .11
Answer: `yes safe` | `yes D1 D4 D7` | `D1 B` | `D7 B` | `skip` | `later D9 3d`
```

Answer grammar, five forms, nothing else:

| owner types | meaning | cannot mean |
|---|---|---|
| `yes safe` | take `selected` on every card with `batch_safe = true` and nothing else | any `differ` card, any irreversible card, any card with a condition |
| `yes D1 D4` | take `selected` on exactly those ids, `differ` allowed because he named them | everything else |
| `D7 B` | take option B on D7 | - |
| `later D9 3d` | re-surface D9 in 3 days; no decision | a default |
| `skip D9` | not now, stays open, ages | auto-apply |

Why this shape: the confusion measured in OD is that bare `yes` meant different things per tag. Removing the bare form (it exists only as `yes safe`) makes the
batch safe by construction: the set it touches is a computed list printed above the prompt, not a property the owner must remember.

Recorder (the part no one does now): on an answer, one writer
1. appends the owner's words **verbatim** (the exact string typed) plus the resolved option to the card's bead as a comment, and for a card spanning beads, to each bead in `unblocks`;
2. flips the bead's label (`ready-for-human` off, `decided` on) so `bd ready` shows what the answer released;
3. writes the ledger event (same `ask-ledger.jsonl` shape), so `tl report` counts it;
4. never closes or edits a bead beyond the comment and label; the agent that follows does the work.

Re-surfacing: cards stay in the page until answered or withdrawn, sorted oldest first; a card older than 7 days shows its age in the header line; a card raised
the same `key` as an open one is merged into it (this is also the notification-repeat fix, H7). No auto-default on silence (section 7, R1).

Where it lives: the card store is the ask store (task-loop owns the verb and the ledger); shelf contributes the **blueprint owner-row cards** (H2) and the **evidence
index** that the cards cite. A second store in shelf would duplicate `tl ask`.

- Problem cited: OD (45 cards, 55 KB, yes ambiguity, N6 files in one worktree, "answers recorded verbatim to the bead" done by hand); ask store (25 open, 45-58 d; 13 of 33 answered).
- Cost: **M** on task-loop (a `decision` kind with batch grammar, the recorder, the page; the option and ledger parts exist), S in shelf (a card template and a doc rule). Tag: **feature**, owner exception needed. **task-loop** for the code.
- Test (behaviour, Given/When/Then):
  - `Given 5 cards, 2 with batch_safe, When the owner answers "yes safe", Then exactly those 2 get their selected option, their beads each get a comment holding the typed string verbatim, and the other 3 stay open.`
  - `Given a card whose selected option is irreversible, Then batch_safe is false whatever the tag says.` (derived field)
  - `Given an open card older than 7 days, When the page is built, Then it is listed first with its age.`
  - `Given two raised asks with one key, Then one card shows with a count.`
  - `Given an answer with typed text "yes safe, but not D4", Then the recorder refuses and names the form it needs` (free text never half-applies).
- Duplicates: task-loop `tl ask` for the store, options and ledger (extend, do not rebuild). No pending shelf bead covers the batch grammar or the recorder. Overlaps OD D16c (where metrics live: nowhere yet) only in that the ledger is the count source.
- Owner decisions needed: W1, W2, W3 (section 6).

## 3. Owner rows in a consumer (Feature H2)

- Problem: a blueprint owner row is a bare finding. In the fda proof the owner met the same 3 rows after every apply (PF; WR 1.1 #6) and the question rounds were
  hand-built by an agent (OD D1, D2: 9 findings turned into 3 sub-cards, 5 of which turned out to be blueprint defects, D2c). WR 1.1 #4: no deadline or default is recorded.
  D7: 12 exceptions written by an agent as if decided; the audit refuses them without the owner's yes, which is right, but the owner never sees a card to say it on.
- Behaviour: for every row with fixer = owner, bare `blueprint` prints one card, not one line. Each row in the standard gains four short fields next to its statement:
  `title` (plain, <= 8 words), `options` (2-4: label, one-line consequence, which file the answer writes), `recommended`, and `reversible`. The card prints what the row saw
  (the 1-4 offending paths), then the options, then the exact answer command: `blueprint answer layout.service-structure B`. That command writes the answer into the
  consumer's `.config/blueprint.toml` with `decided_by = "owner"` and the date, nothing else. The plan's `Next:` line names the first card (AQ Q8 shape), not a list.
  Rows that an agent can settle with evidence are not owner rows (OD D2c: lock files, tool configs, ignored paths must never reach the owner).
- Output cap: cards are printed in order of what they unblock, at most 3 per run, then `+N more: blueprint --owner`. Not 11 at once (PF's first run: 11 owner rows).
- Cost: **L** (a field set per owner row across concerns; the answer verb; the cap). Start with the 3 rows PF keeps hitting: M. Tag: **feature**.
- Test: `Given a repo with layout.service-structure failing on 4 paths, When "blueprint" runs, Then stdout holds one card naming the 4 paths, 2-4 options, a recommended one and one answer command` and `When the answer command runs with option B, Then blueprint.toml gains one entry with decided_by = "owner" and a second run lists no card for that row`.
- Duplicates: none in shelf; bead `.113` (node rows, in progress) removes some owner rows at the source and is complementary. The decision flow H1 is the other end of the same card (the answer grammar must be the same; share the schema, D-W4).
- Conflicts: AQ Q4/Q6 (`--json` carries rows, exit table): the card adds a `cards` array to `--json`. Adding an `answer` verb conflicts with the `.115` "one command pair" direction (WR 2.2 retires verbs): the answer could be a `--answer ROW=OPTION` flag of bare `blueprint` instead; **owner decision W4**.

## 4. Quick wins (<= 1 day each)

Ranked by owner time saved per week of this run's pattern, then by cost.

### H3. A progress line on every long run (rank 2)

- Problem: apply 636-1,379 s, audit 591 s, green gate 106-241 s (WR 1.1; TW; GT). Output during the wait is nothing (gate) or 11 identical "still running Ns" lines (audit);
  the tool limit is 120 s, so the human watching in the app and the agent polling both see "running" with no information. A 26-second lease wait said only "held by gate in /private/var/..." (CR 0).
- Behaviour: one stderr line, rewritten in place on a TTY, one new line every 30 s when not: `check: step 7/18 test, 62 s of ~90 s typical, total 3:10 of ~4:00`. The "typical" is the median of the last
  5 receipts for that step (the gate already keeps durations: `~/.config/task-loop/check-durations` and the gate-runner receipts, GT); first ever run prints `no history`. A lease wait names the holder's repo folder name and its age.
  Apply prints its stage names (plan, write, verify clean clone 1/1, restore) the same way. Same lines are the AQ Q5 "one heartbeat line" (agents read the last line; humans read the same).
- Cost: S for the line and the history read; M if apply's stages need instrumentation. Tag: **feature**.
- Test: `Given a gate with 3 steps and a history file, When it runs on a non-TTY, Then stderr gains at most one line per 30 s and the last line names the step and the typical time`; `Given no history, Then the line says "no history" and never a made-up estimate`.
- Duplicates: bead `.152` (gate time) is about wall time, not signal; AQ Q5 (audit one line) is the agent half; share the implementation, one bead.
- Rank reason: every owner wait in this run (three 10-23 minute applies, plus audits) had no signal; cheapest on the list.

### H4. Stagger and surface expiry (rank 3)

- Problem: 12 exceptions, one expiry, 42 days out (OD N5, D7). On that date every confirmed exception fails together; before it, nothing warns. The same pile also hides which exceptions
  are durable shape and which are test debt (OD N5: rows 1, 7 durable; 2, 10, 11 debt).
- Behaviour: (a) `blueprint` prints `expiring within 30 days: N (earliest <date>, <row>)` as one line in the plan, and a card per expiring exception through H2 (renew / refuse / make durable). (b) the audit warns when more than 3 exceptions share one expiry date
  ("12 expire on 2027-01-31; stagger or mark durable"). (c) an exception is either dated debt or durable with an ADR reference, never an arbitrary date: a durable one carries `adr = "..."` and has no expiry (the epic's own wording: "customizations as expiring exceptions or durable shape").
- Cost: S for (a) and (b); (c) is a schema change, M. Tag: **feature** for (a)(b); (c) belongs to the epic's design (fits `.60`/exception design if open; not verified which bead).
- Test: `Given 12 exceptions with one expiry date, When "blueprint --audit" runs, Then one warning names the date and the count`; `Given an exception expiring in 20 days, Then bare "blueprint" prints the count line`.
- Duplicates: none found among pending beads for the warning; the dated-vs-durable shape is the epic goal, not a separate bead I verified.

### H5. Plain names and a no-bare-id rule for everything the owner reads (rank 4)

- Problem: OD needed an 8-term glossary and still names cards by rule id (`layout.service-structure`, `framework.vite.tests`). CLAUDE.md already forbids a bare id plus "go look it up". Rows are called `owner rows`, `agent rows`, `unproven-standard`, `audit-only` in the owner's face. `blueprint --list` names 232 rows by id (TW).
- Behaviour: a lint over card text and over the plan's owner-facing lines: (1) a card/row title exists and is <= 8 words; (2) every id in the owner-facing text is followed by its title; (3) any term from a small controlled list (the OD glossary's 8) used without a one-line gloss on first use fails. One place defines the glossary (CONTEXT.md already holds "vocabulary: types only"; the owner-facing gloss lives in the card template, not duplicated).
- Cost: S. Tag: **defect** against the owner's stated rule (CLAUDE.md), cheapest rule on the list.
- Test: `Given a card without a title or with an id that has no title next to it, Then the lint fails and names the card`.
- Duplicates: none. Conflicts: the "owner row" word itself is in the epic and the owner has said "owner rows" himself; renaming it is an owner decision, not proposed here (W5).

### H6. A merging session removes its own worktree; one line says what is safe to sweep (rank 5)

- Problem: 57 worktrees listed, 38 of 50 merged at OD time; ADR 0009 counts "removed" as finishing; the rule is not followed (OD D22). `tl worktrees clean` already removes owned merged clean ones; nothing calls it.
- Behaviour: the landing step (merge) removes the worktree of the branch it just landed and says so in one line; the SessionStart/status line prints `worktrees: 57, 38 removable (tl worktrees clean)` when removable > 5. No repo tool deletes other sessions' folders (OD D22 option C refused).
- Cost: S (call existing verb at landing; one status line). Tag: **defect** (an accepted ADR not followed). **task-loop** for the landing hook.
- Test: `Given a landed branch with a clean worktree, When the landing finishes, Then the worktree folder is gone and the output names it`.
- Duplicates: OD D22 card (the decision); `.9`-style bead not applicable. If the owner answers D22 yes, this is the implementation.

### H7. One notification per cause (rank 6)

- Problem: 14 of 33 raised asks share one key; only 18 of 33 carry a non-empty `similar` list (ask ledger). The same defect shows in 2-3 evidence docs (WR 2.1) and the owner reads each. Agents repeat "still running" and the same refusal text.
- Behaviour: a raise whose `key` matches an open ask appends to it (count + last seen) instead of creating a new ask. Evidence docs: the umbrella (WR 2.1 merged table) is the one the owner reads; the three sources link to it. In the gate/audit, repeated identical warning lines print once with `(x6)` (TW row `blueprint.log`: 6 identical lines; AQ Q10).
- Cost: S in task-loop (key already computed); S for the log collapse (AQ Q10 owns it). Tag: **feature**. **task-loop** for the ask part.
- Test: `Given an open ask with key K, When a second ask with key K is raised, Then one ask exists with count 2 and the ledger holds both events`.
- Duplicates: AQ Q10 (log boilerplate) for the log half.

## 5. Structural (> 1 day, or needs the owner's design call)

### H8. A one-screen "what waits for me" at session start (rank 7)

- Problem: the owner opens a session and must ask "what is open for me". Sources are scattered: ask inbox (25 open), `ready-for-human` beads (2 outside the epic, OD N7), pending cards, expiring exceptions (H4), proposed ADRs (2, OD N7), worktree count (H6). `tl status` shows asks, loop and versions (<= 40 lines, 8 KB) but not the other four.
- Behaviour: one function builds `waiting: 3 decisions (oldest 12 d), 2 beads ready-for-human, 1 exception expiring in 9 d, 2 ADRs proposed, 38 worktrees removable` as one line then the H1 page when the owner asks. It is read-only. It goes on the same surface the owner already looks at; whether that is `tl status`, the dashboard (127.0.0.1:3100) or the session banner is the **owner's call (W6)**; there is no evidence in this run of which one he reads.
- Cost: M (aggregation across task-loop, bd, blueprint; each source exists). Tag: **feature**. **task-loop**.
- Test: `Given 2 open asks and 1 ready-for-human bead, When the waiting line is built, Then it states both counts and the oldest age, and exits 0 with no write`.
- Duplicates: `tl status` (partial). Ranked structural because it only pays once H1 and H4 supply the data.

### H9. Decisions have a durable home before they are shown (rank 8)

- Problem: OD and the Run 5 evidence lived in one uncommitted worktree (N6); the tool loss was a reboot or a sweep away (D22 would have removed it). The 45 cards are also an artefact the owner re-reads; the answered ones should not stay in the page.
- Behaviour: a card is committed (or stored in the ask store) the moment it is created; the page shows only open cards; answered cards move to one `decisions` log per epic (card, owner's words, date, the bead comments written). Nothing waits for a human to remember to commit.
- Cost: S once H1 exists (the ask store is already local state; committing the evidence index is a rule). Tag: **defect** (N6 is already an open card).
- Test: `Given a card is created, Then it exists in the store before any prompt is shown`.
- Duplicates: OD N6 (the one-off); this is the standing rule.

### H10. Dashboard that shows the same page (rank 9, evidence thin)

- Problem: the board server on 127.0.0.1:3100 exists and was DOWN at read time (`tl dash status`). I found no record of what the owner reads there, so the proposal is only: it must render the H1 page and the H8 line, no new data, no new control until the page works in text.
- Cost: M (**task-loop**). Tag: **feature**, last on purpose.
- Test: `Given open cards, When the dashboard loads, Then it lists the same ids and ages as the text page`.
- Duplicates: task-loop's own dashboard work (not inspected).

## 6. Summary, ranking, decisions

| rank | id | feature | problem cite | cost | tag | duplicates a pending bead? | where |
|---:|---|---|---|:-:|---|---|---|
| 1 | H1 | decision flow: one page, one word, batch `yes safe`, verbatim recorder, re-surfacing | 45 cards, 55 KB; yes ambiguity; 25 asks open 45-58 d | M | feature | extends `tl ask`; no shelf bead | task-loop + shelf card template |
| 2 | H3 | progress line on long runs | 636-1,379 s apply, 591 s audit, 106-241 s gate, 11 identical heartbeats | S (M with apply stages) | feature | shares AQ Q5; not `.152` | shelf (gate-runner, blueprint) |
| 3 | H4 | expiry surfaced and staggered | 12 exceptions, one date, 42 d out | S/M | feature | none verified | shelf (blueprint) |
| 4 | H5 | plain titles, no bare ids, glossary lint | 8-term glossary; ids as card names; CLAUDE.md rule | S | defect | none | shelf |
| 5 | H6 | merging session removes its worktree; status line | 57 worktrees, 38 merged | S | defect | OD D22 (the decision) | task-loop |
| 6 | H7 | one notification per cause | 14 of 33 asks one key; 5 defects in 2-3 docs | S | feature | AQ Q10 (log half) | task-loop + shelf |
| 7 | H2 | owner-row cards in a consumer | 3 owner rows after every apply, hand-built cards | L (M for the first 3 rows) | feature | none; complements `.113` | shelf (blueprint) |
| 8 | H8 | "what waits for me" line | 5 scattered sources | M | feature | `tl status` partial | task-loop |
| 9 | H9 | decisions durable before shown | N6: evidence in one worktree | S after H1 | defect | OD N6 | both |
| 10 | H10 | dashboard shows the same page | board DOWN; no read evidence | M | feature | task-loop's own | task-loop |

H2 is ranked 7 only because it costs L and needs H1's grammar first; as a feature in its own right it is the larger win for the owner of a consumer (it ends the 3 owner rows
re-met after every apply). Quick wins: H3, H4, H5, H6, H7 (all S). Structural: H1, H2, H8, H9, H10.

Owner decisions the proposals need (nothing here is decided; answer in the H1 grammar once it exists, or in words):

| id | decision | recommended |
|---|---|---|
| W1 | Allow a bare `yes` in a batch at all, or only `yes safe`? | only `yes safe`; a bare `yes` is refused with the grammar |
| W2 | What makes a card `batch_safe`: reversible + agree/nopick + no condition + one repo | yes, derived by the tool, never hand-set |
| W3 | Re-surface cadence for an unanswered card: age shown from day 7, no auto-default | yes (rejects R1) |
| W4 | Owner-row answer: a new `blueprint answer` verb, or a flag of bare `blueprint` (fits `.115`'s "no new verbs") | a flag |
| W5 | Rename "owner rows" / "agent rows" in the owner-facing text | not now; add titles first (H5) |
| W6 | Which surface carries the "waiting" line: session banner, `tl status`, dashboard | session banner (it is read without a request) |
| W7 | Cut-off exception for H1, H3, H4, H7, H2, H8, H10 as features; H5, H6, H9 as defects | defects yes; features one by one |
| W8 | Where the card schema lives so H1 and H2 share it | the ask store's option shape; shelf only mirrors it |

Candidate beads (NEW, not filed; filed only on the owner's word): H1 (task-loop request plus a shelf card template), H3, H4, H5, H6 (task-loop), H7, H2, H8, H9, H10. Pending-bead overlaps: none cover H1-H5 or H7-H10; H6 is the D22 card's implementation; H3 shares the heartbeat with AQ Q5 and should be one bead.

## 7. Rejected (no evidence, or the evidence argues against it)

| proposal | verdict | why |
|---|---|---|
| R1. auto-apply the selected option after N days of silence | ❌ | 13 of 33 asks answered; silence on the rest is not consent. OD itself says "nothing here is decided: every Selected is a recommendation". An auto-default turns a recommendation into a decision with no owner |
| R2. a bare `yes` that works per card tag | ❌ | this is the confusion measured in OD "Batch answers" (yes means a different thing per tag) |
| R3. a notification channel (push, email, chat bot) for open decisions | ❌ | no evidence the owner misses a banner; the 25 stale asks are a re-surfacing gap in a place he already looks, not a channel gap. Untested |
| R4. a new dashboard widgets/controls before the text page | ❌ | no evidence of what the owner reads at 127.0.0.1:3100; H10 only mirrors H1 |
| R5. a second card store in shelf | ❌ | duplicates `tl ask` (options, ledger, answer verbs exist) |
| R6. shorten OD by dropping context | ❌ | CLAUDE.md: "Compress the words, never the content" for a decision request; the fix is the page + cards (two levels), not less context |
| R7. a `blueprint decide` interactive prompt (TTY) | ❌ | blueprint has no prompts by design (AQ section 1: "no interactive prompt", met); the owner answers in chat or the ask store |
| R8. the owner sets deadlines on rows | untested | WR 1.1 #4 names the missing deadline, but no evidence he would set one; H4 shows age and expiry instead |
| R9. a per-session recap of what changed | ❌ | CLAUDE.md "never recap the work already shown"; the bead comments and ledger are the recap |
| R10. an LLM that writes the batch yes for him | ❌ | opposite of "safe by construction"; the derived `batch_safe` field is deterministic |

## 8. Not measured, said plainly

- Owner time. No transcript of the owner reading OD or answering cards was counted; the numbers are sizes and counts, not minutes.
- Whether answered asks relate to their `answer` event in every case: 13 answer events versus 9 `status = answered` files; some answers may predate the ledger or be recorded elsewhere. Open-ask ages are from the file `t` field, an epoch the CLI reports as ~67,000 minutes.
- Dashboard content: not opened, server was DOWN. Anything about it is a request to task-loop, not a finding.
- The 57 worktrees: none inspected for merge state in this run; 38 merged is OD's figure at its time.
- Whether the owner reads the `Next:` line, the session banner or the dashboard first (W6 rests on this).
- Cost estimates S/M/L are reading-based, not built.
