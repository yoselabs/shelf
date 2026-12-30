# Domain language and decisions

| what | where | rule |
|---|---|---|
| Glossary | `CONTEXT.md` at the repo root | One canonical name per concept; each entry: a one-line definition + `_Avoid_:` names. Use them in code, tests, beads, commits |
| Decisions | `{{decision_dir}}/NNNN-slug.md` | One file per topic, numbered, never renumbered. Living: rewritten when the decision changes |
| Decision index | `{{decision_dir}}/INDEX.md` | Generated from ADR frontmatter; never hand-edit. Open an ADR only to challenge or change it |

## CONTEXT.md

- Add a term the moment a concept needs a name; a term changes → rename in code.
- A term in two senses = two terms: resolve, don't footnote. Define only what is yours.

## ADRs

- Frontmatter: `id`, `title`, `statement` (one line, the decision as it stands), `concerns`, `status`
  (proposed/accepted/superseded/rejected), `decided_by` (an agent's draft never claims `owner`), `updated`; `{{decision_dir}}/README.md`, when present, adds required fields.
- Body: decision and why on top; rejected options, one line each with the reason; `## History` below: dated entries (what
  changed, the trigger, why the dropped choice was dropped).
- Decision changes: rewrite the top, move the old one into History. Never a second ADR for one topic. An ADR amending another →
  fold it into the earlier file; mark the amender superseded.
- Write one when a choice has two defensible answers and a cost, or overrules a default.
- Draft as `proposed`; ask the owner before recording it accepted.
- After any ADR change, from the repo root: `{{decision_index_command}}` (the gate fails on a stale index).

## Matt Pocock's skills

Where they meet this layout, this layout wins: `CONTEXT.md` is the only glossary; ADRs keep the format above; never run
`setup-matt-pocock-skills` (it rewrites seeded `docs/agents/` files; change them through the template).
