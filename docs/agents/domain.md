<!-- rendered by `blueprint gate render` sha256=4db5828dccbedfb0: never edit -->
# Domain language and decisions

| what | where | rule |
|---|---|---|
| Glossary | `CONTEXT.md` at the repo root | One canonical name per concept; each entry: a one-line definition + `_Avoid_:` names. Use these names in code, tests, beads, commits |
| Decisions | `docs/adr/NNNN-slug.md` | One file per decision topic, numbered, never renumbered. Living: rewritten when the decision changes |
| Decision index | `docs/adr/INDEX.md` | Generated from ADR frontmatter, one line per decision in force; never hand-edit. Enough to work: open an ADR only to challenge or change it |

## CONTEXT.md

- Add a term the moment a concept needs a name; a term changes → rename in code.
- A term in two senses = two terms: resolve, don't footnote.
- General engineering words keep their meaning; define only what is yours.

## ADRs

- Frontmatter: `id`, `title`, `statement` (one line, the decision as it stands), `concerns`, `status`
  (proposed/accepted/superseded/rejected), `decided_by`, `updated`.
- Body, short: decision and why on top; rejected options, one line each with the reason; `## History` below: dated entries,
  each with what changed, the trigger, why the dropped choice was dropped.
- Changing a decision: rewrite the top, move the old one into History. Never a new ADR for the same topic (splits history).
- An ADR amending another (imported records often do) → fold it into the earlier file (decision as it now stands + a History
  entry naming the amender); mark the amender superseded.
- Write one when a choice has two defensible answers and a cost, or when overruling a default.
- After any ADR change: `python -m any_knowledge index --write` (the gate fails on a stale index).

Draft as `proposed`; ask the owner before recording it accepted.

## Matt Pocock's skills

Installed at project scope in every repo (.claude/settings.json, checkpoint `agents.pocock-skills`). Where they meet this
layout, this layout wins:

- `CONTEXT.md` is the glossary: read and extend it; never a second glossary file (GLOSSARY.md or other).
- `docs/adr/` keeps the format above (frontmatter, decision on top, `## History`), not the skills' ADR format.
- Never run `setup-matt-pocock-skills` here: it rewrites `docs/agents/` files (issue-tracker, domain, …) that any-knowledge
  seeds. Change those through the template.
