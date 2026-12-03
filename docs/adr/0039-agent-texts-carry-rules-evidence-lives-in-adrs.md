---
id: 0039
title: Text an agent reads carries rules only; the evidence behind them lives in ADRs
statement: AGENTS.md, docs/agents, skills and prompts state rules as commands and fragments, without history, dates or measurements; the evidence that earned a rule is kept in an ADR's History.
concerns: [knowledge, workflow]
status: accepted
decided_by: owner
updated: 2026-12-04
distilled_into: any-knowledge template `writing-for-agents.md`, seeded into every blueprint repo and listed in the AGENTS.md block (test_writing_for_agents_is_seeded_in_every_repo_and_listed_in_the_block)
---

# 0039 — Agent texts carry rules; evidence lives in ADRs

## Decision

- Every text an agent reads (AGENTS.md, `docs/agents/`, a skill, a prompt, a helper's brief) follows
  `writing-for-agents.md`: command first, rules as fragments, structure over sentences, a reason only where an agent would
  argue the rule away without it.
- No history, dates, incidents or measurements in those texts. The evidence goes to the ADR of the rule's topic; with no
  such ADR, to the list below.
- Shortening keeps every rule and every literal a test or an agent matches on.

Why: each word of those texts is paid on every session's read; the story behind a rule is read once, by whoever
challenges it.

## Rejected

- Keeping a one-line reason per rule everywhere: most rules are followed without one, and the reason is what grows.
- A separate evidence file next to each template: a second copy to keep in step; ADRs already hold history per topic.

## Evidence cut from the agent texts (2026-12-04)

Kept here so a challenge to a rule can find what earned it. Topic ADRs already holding theirs: 0019 (the commit-hook stash
race, prek 0.3.6), 0025 (`serve --help` started a server).

- **Affected tests are not enough per change** (constitution art. 1): lifesim, 79 cases, the narrowed gate caught 1-3 of 22
  reds; a full run per change costs minutes.
- **One stage per bead** (constitution art. 12): task-loop data, a 1-stage bead landed 84% vs 63% for 2 stages, 4.3M vs
  11.3M tokens.
- **One gate per box** (gate.md): 2026-10-20, four gates at once on a 6-CPU box took 11-14 min instead of 2; a push was
  killed.
- **Hermetic tests** (testing.md): shelf 2026-10, tests' `git -C <tmp>` under a pre-push hook rewrote the repo's own files.
- **Parallel-safe tests** (testing.md): a2kay 2026-10, a freed "unreachable" port got a parallel server; its 401 read as an
  auth failure.
- **Workflow tests first** (testing.md): in one codebase most closed bugs were workflow-shaped while unit tests stayed green.
- **Unity "(seen)" rows** (unity.md): reproduced on 6000.7.0b4: fake null, cold-Library GUID, `async Awaitable Start()` in
  PlayMode.
- **editing.md**: four failures: a regex clipped an argument list, a script printed `MISS` and exited 0, a syntax error
  surfaced only at first run, the owner was asked to review a throwaway script.
- **Gherkin only where steps are shared** (AGENTS.md): 2026-10-10, a pilot rewrote mcp-bridge and git-porcelain as features;
  both grew 50-90% in lines, their steps being theirs alone.
- **No spec tool** (AGENTS.md): OpenSpec removed 2026-11-19. **AGENTS.md is the only instructions file**: owner, 2026-11-20.
- **agentic-delivery.md**: from task-loop, delegate, shelf and lifesim, 2026-10, studies arch-study-1025 (82, 88, 90, 91, 93,
  94; the files stayed in the retired `~/Documents/Drop`). Per-row numbers: study 29, 37%/30% of tokens; 38 tests and 17
  tests; 348 s of 1,930; 62 → 19 tables; 7-15 min fix rounds, 284 min/week; shards 1.47x vs 1.19x; Defender 1-14 ms per
  write+close; tl-7y6.1.1 86 vs 119 min; ~4,000 tests at 92/90 floors; a 34 s history scan; task-loop 552 tests, 18% of CPU
  in one `setUp`.

## History

- 2026-12-04: decided (shelf-l81t): templates and the blueprint skill shortened 15,055 → 12,418 words, the shelf's
  AGENTS.md 2,453 → about 1,070, `writing-for-agents.md` added as an always-seeded template; the evidence above moved here.
