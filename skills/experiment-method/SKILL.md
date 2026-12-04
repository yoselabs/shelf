---
name: experiment-method
description: Design and run a fair experiment that compares two ways of doing something with noisy runs (two agent configurations, prompts, models, tools). A/A noise first, sample size before running, confounders listed, stop rule, what would change your mind. Invoke as /experiment-method with the question to answer.
disable-model-invocation: true
---

# experiment-method

Goal: a verdict the data supports, or an honest "cannot tell". You design and run; the owner decides
what the result means. Every number from a small sample is exploratory: say so.

**Resume rule:** after compaction or a new session, re-invoke the skill and re-read the frozen spec and
the results files (step 1, step 7); continue from the last finished run.

## Steps

| # | step | output |
|---|---|---|
| 1 | **Freeze.** Question, one primary measure, arms, task text, tool and model versions, base commit, settings. Write them to a spec file; never edit it mid-experiment. | spec file |
| 2 | **Say what would change your mind**, before any run: the effect size that counts, the result that kills the idea. | two lines in the spec |
| 3 | **A/A first.** Run both arms identically. The spread is your noise floor. A claimed effect below it is noise. | noise per measure (sd, % of mean) |
| 4 | **Size the sample before running.** n per arm from the A/A sd and the smallest effect that matters. Cannot afford it: say "cannot show an effect this small" now, not after. | n, cap on cost and time |
| 5 | **Screen tasks.** Each must be able to fail and to pass, and must not depend on files the arms may not touch. Run one, then one pair, then the rest. | task list |
| 6 | **Run.** Block-randomised pairs (one of each arm, random order inside the pair), fixed number in flight, fresh isolated workspace per run. Record concurrency and load per run. | one result file per run |
| 7 | **Read.** Paired comparison with an interval, not a bare mean. Report denominators. Count failures and holds as results; never drop them. | results table |
| 8 | **Stop** at the rule written in step 4: n reached, cost cap hit, or the interval already excludes the effect that matters. Never stop on a lucky early gap. | verdict: better, same, cannot tell |

## Confounders to list (and control or record)

| confounder | control |
|---|---|
| cache warmth (same prefix, different cost) | report cached and uncached input separately |
| concurrency, host load, time of day | fixed in flight, block-randomise, record |
| the agent can see the check or the task text | never call a check hidden unless it is out of the agent's reach |
| different profiles or configs between arms | one frozen spec; never compare across specs |
| stage mix (plan vs implement vary differently) | compare each stage on its own |
| task too easy (100% pass, nothing to measure) | screen tasks, step 5 |
| flaky environment, not the arm, causes failures | read the first failures by hand before counting |
| unblinded reader | say so in the report |

## Report

One table: arm, n, pass count, measure with interval. Then: noise floor, what was not measured,
verdict, and what would change your mind. Keep the raw per-run files, not the run trees.

## Gotchas

- One A/A pair cannot be interpreted. Typical agent-run noise is 5 to 15% of the mean, so a 10% effect needs well over 10 runs per arm.
- Same instruction, different behaviour between runs is normal; do not explain one run.
- A cost win with a quality loss is not a win: report both measures.
- Keep an append-only log of observations: change status and say why, never delete a row.
- Runs spend money. Put the cap in the spec and stop at it.
