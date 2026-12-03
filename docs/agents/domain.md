<!-- rendered by `blueprint gate render`: never edit -->
# Domain language and decisions

| what | where | rule |
|---|---|---|
| Glossary | `CONTEXT.md` at the repo root | One canonical name per concept; each entry has a one-line definition and `_Avoid_:` names. Use these names in code, tests, beads and commits |
| Decisions | `docs/adr/NNNN-slug.md` | One file per decision topic, numbered, never renumbered. Living: rewritten when the decision changes |
| Decision index | `docs/adr/INDEX.md` | Generated from ADR frontmatter, one line per decision in force; never hand-edit. It is all you need to work: open an ADR only to challenge or change it |

## CONTEXT.md

- Add a term the moment a concept needs a name; rename in code when a term changes.
- A term in two senses is two terms. Resolve it, do not footnote it.
- General engineering words keep their ordinary meaning; define only what is yours.

## ADRs

- Frontmatter: `id`, `title`, `statement` (one line, the decision as it stands), `concerns`, `status`
  (proposed/accepted/superseded/rejected), `decided_by`, `updated`.
- Body, short: the decision and why on top; rejected options, one line each with the reason;
  `## History` below: dated entries, each with what changed, the trigger, and why the dropped choice was dropped.
- Changing a decision: rewrite the top, move the old decision into History. Do not open a new ADR for
  the same topic; that splits its history.
- Found an ADR that amends another (imported records often do): fold it into the earlier file, which
  gets the decision as it now stands and a History entry naming the amending ADR; mark the amender superseded.
- Write one when a choice has two defensible answers and a cost, or when you overrule a default.
- After any ADR change: `python -m any_knowledge index --write`; the gate fails on a stale index.

Ask the owner before recording a decision as accepted; draft it as `proposed`.

## Matt Pocock's skills

Every repo installs them at project scope (in .claude/settings.json, checkpoint `agents.pocock-skills`). Where they
meet this layout, this layout wins:

- `CONTEXT.md` is the glossary. Read and extend it; do not create a second glossary file (GLOSSARY.md or any other).
- `docs/adr/` keeps the format above (frontmatter, decision on top, `## History`), not the skills' own ADR format.
- Do not run `setup-matt-pocock-skills` over this repo: it rewrites the files in `docs/agents/` (issue-tracker, domain and the rest), which any-knowledge seeds. Change those through its template, not the skill.
