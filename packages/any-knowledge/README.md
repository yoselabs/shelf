# any-knowledge

Knowledge a repo keeps, apart from the blueprint gate, and the agent-doc templates `blueprint gate render` renders from (`templates/`).

| verb | does |
|---|---|
| `python -m any_knowledge index [--write]` | print or write `docs/adr/INDEX.md`, one line per decision in force |
| `python -m any_knowledge check [--glossary] [--docs FOLDER]` | exit 1 on a malformed ADR, a stale index, or (asked) a missing glossary, a malformed `Term \| Meaning` table or a term defined twice, or a FOLDER/INDEX.md that lacks a row for a file, has a row without a file, repeats or misorders a row or gives a class outside built/design/evidence |
| `python -m any_knowledge extract [--budget N] [--priority TERM]` | print the glossary terms (CONTEXT.md or docs/glossary.md) that fit N bytes, priority terms first |

A repo adopts it by running `check` from its `check-extra` recipe; a repo with no `docs/adr/` runs nothing. Temporary package: the name and home are the owner's call.
