# The blueprint rule floor (proposal, 2026-12-25; not yet accepted)

Owner's direction: one strict rule set per language, demanded by blueprint, inherited by each repo (add only), no docstring requirement, no room for an agent to excuse itself.

Inputs: `ruleset-comparison.md` (repo root of this worktree, untracked) and three research reports in the session scratchpad `ai-guardrails/` (evidence, configs, evasion). No source measures size limits, strictness levels or comments-as-excuses: those choices are judgement.

## Rules
1. No warnings (owner, 2026-12-25): a rule is an error or it is off, and any warning a tool still prints fails the run. Biome defaults many to warn or info.
   Proposed, awaiting the owner: ban docstrings except those a program reads (tool descriptions, CLI help, schema descriptions).
2. Ruff: `select = ["ALL"]` minus a reasoned off list, pinned version, plus the chosen preview rules (PLR1702, PLR0914, PLR0916, PLW1514, RUF052). Complexity 10 (fda's value). No `D` presence rules.
3. Pyrefly: strict preset, every error kind except the reasoned six in the comparison.
4. Biome: recommended plus the added rules in the comparison, nursery included, pinned version.
5. tsc: `strict`, `noUncheckedIndexedAccess`, `exactOptionalPropertyTypes`, run by the gate.
6. Turn off `SIM105`: it rewrites `try/except/pass` into `suppress(Exception)`, which no rule flags.
7. `banned-api` entries whose message names the replacement.

## Constructs counted, shrink-only (extends stack.inline-escapes)
Broad excepts and `suppress(Exception)`, casts, `Any`, test skips and xfails, patches of the unit under test, docstrings over 9 lines, comment blocks over 3 lines. Gate the construct, never the wording.

## Holes to close with it
- A repo's `per-file-ignores` is not compared with the base.
- `[[approval]]` lives in the repo's own file; nothing shows who wrote `decided_by = "owner"`. Needs a check outside the agent's tree. Separate decision.
- `--no-verify` is stopped only by a written rule.
- `PGH`, `PT`, `FIX` are off today.
- blueprint-v0.46.0 has no suppression count: a2kay's are uncounted until the next release.

## How repos get green
Safe autofix and format, then freeze the remaining counts per rule; counts only fall.
