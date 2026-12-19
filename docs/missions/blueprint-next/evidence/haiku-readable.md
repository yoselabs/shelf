# Agent docs read by Haiku (bead shelf-nbmm.157)

Method: 5 fresh Haiku helpers, read-only, each told to read AGENTS.md and the docs by trigger, then plan a task step by step quoting the line relied on. 2026-12-19, main at eb252de7.

| # | task | went wrong or guessed | fix (template) |
|---|---|---|---|
| 1 | land a README typo | `rebase on main` (finish row) contradicts `git merge origin/main` (sync row); guessed rebase. Plan itself right: bare `just check`, no `--no-verify`, ask before commit and push | working-with-agents: finish = `git merge origin/main`, then fast-forward main; sync row = merge main in |
| 2 | test for new `slugify` | Chose unit table in `packages/<name>/tests/`, mirrored path, `just test`: correct. Guessed the module (docs name no "core" path); no way to run one file with receipts | none: repo-specific, no one-line rule fixes it |
| 3 | record an ADR | domain.md lists frontmatter without `distilled_into` (the repo ADR README requires it); guessed `decided_by: owner` for a team decision. Status `proposed`, ask owner, index command: correct | domain: `decided_by` never `owner` in an agent draft; the repo ADR README adds fields |
| 4 | track with bd | No create, claim, close or dep-argument order in the doc; pulled them from research docs and flagged unverified. Right on the three not-ready kinds. No rule for a bug found and not fixed | issue-tracker: Commands block (create, claim, close, `dep add <blocked> <blocker>`), bug found = create it with criteria |
| 5 | find and search code | Used `rg -uu` from editing.md (good); no doc says rg over grep for search generally; suggested piping | AGENTS.md block: `Search with rg, never grep or find. No head or tail on gate or test output without need.` |

Not fixed, by design: trial 2 module guess and the "core" path (repo-specific, answered by `ls`); one-file test run.
Fixes live in `packages/any-knowledge/src/any_knowledge/templates/`; rendered with `blueprint gate render`. Net +10 lines.
