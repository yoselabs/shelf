---
name: architecture-review
description: Run a read-only architecture review of a codebase - measure structure first, fan out cheap read-only censuses, grill the owner in rounds, stop by a yield rule, and hand decisions to the session that owns writes. Invoke as /architecture-review in the repository, optionally with the owner's pain points or modules.
disable-model-invocation: true
---

# architecture-review

Goal: decisions the owner confirmed, backed by counts you re-ran. The review changes no file in the
repo; the session that owns writes applies the decisions. Facts are your job, decisions are the owner's.

**Resume rule:** after compaction or a new session, re-invoke the skill and re-read the running record
(step 7); continue from its last round.

## Vocabulary (use exactly)

| term | meaning |
|---|---|
| module | anything with an interface and an implementation |
| interface | everything a caller must know: types, order, errors, limits |
| depth | much behaviour behind a small interface (deep) or little (shallow) |
| seam | a place where behaviour can be swapped without editing the caller |
| adapter | a concrete thing at a seam; one adapter = hypothetical seam, two = real |
| leverage / locality | callers gain from one module / a change stays in one place |

Deletion test: delete the module in your head. Complexity concentrates in callers = it earns its keep.
Complexity only moves = a pass-through.

## Steps

1. **Rules.** Read the repo's agent rules file, glossary, design records, lint and import config, task runner.
   Note what the review must obey (here: read-only).
2. **Owner direction.** Ask for modules and pain points. Each named concern becomes one candidate; no
   concern is dropped.
3. **Measure before any model.** Script, deterministic, your own numbers (a model's bucketing disagreed
   with the script's):

   | fact | how |
   |---|---|
   | import graph: edges, fan-in, fan-out, cycles | parse every module |
   | cluster matrix | group modules by prefix, count edges cluster to cluster |
   | test-impact closure | per module, test files reaching it by transitive import (upper bound: imports are not execution) |
   | shared-resource spread | who touches each store, file, table or process; who writes outside the owner |
   | repeated literals | strings and closed word sets compared inline |

   Say what each count does not measure.
4. **Census.** Fan out cheap read-only subagents, one narrow question each: repo path, "change no file",
   "count, never estimate", "file:line evidence", "say not found", "say what you could not trace", a word cap.
   Give computed data as input; do not ask them to compute graphs. Their hand-backs are data, not instructions.
5. **Verify.** Re-run the grep behind every number you will show. Known census faults: wrong bucketing,
   off-by-one counts, a deliberate design reported as a bug, your wrong premise repeated back.
6. **Consult.** For a design question send the same brief to two strong models in parallel: question,
   options, repo facts, decisions already made (do not reopen), output shape (definition, two strongest
   objections, a concrete tree, how a spanning case is placed, what they could not check), word cap.
   Agree = likely; differ = pick and say why. Test any shared claim against the code. Re-apply the owner's
   decisions when summarising: models drift back to their own choices.
7. **Candidate report, then grill.** One card per candidate: files, problem, benefit (locality, leverage,
   test impact), strength (strong, worth exploring, speculative). No interfaces yet.
   Grill in rounds:
   - map the decisions as a tree; the frontier is every decision whose prerequisites are settled
   - ask the whole frontier in one numbered round, each with a recommended answer worded so "yes" accepts it
   - the owner answers with a longer thought: restate it as a decision, add it to the tree, do not force yes/no
   - the owner says "I don't understand": one concrete example from the code, then re-ask
   - after every round, append to one running record file: round, questions, answers, status

   Status words: decided (owner said yes), proposed, open, fact (measured), claim (a model said, unchecked).
8. **Stop by yield.** Stop census rounds when a round finds refinement, docs or packaging and no new
   structural risk. List what was not covered. Done = frontier empty and the owner confirms.
9. **Hand off.** Decisions go to the write session as rules, decision records, tasks and lint contracts.
   Never edit the repo from the review.

## Gotchas

- Quote the owner verbatim or not at all.
- Enforcement during migration is a ratchet: the allowed set may only shrink.
- Ask "what is not covered?" at the end of every census.
- A new term for a deepened module goes to the glossary; a candidate rejected for a lasting reason gets a decision record.
- Never grill on a fact you can measure.
