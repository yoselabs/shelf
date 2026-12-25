# Linters read everything

Epic `shelf-qoh5`. Stages are its children; this file holds the design, the beads hold the state.

## Rules (owner, 2026-12-25)

- Never accept a circular dependency.
- Every linter reads every code file a real interpreter or compiler would load, `__init__.py` and `__main__.py` included.
  Snippets inside documents are not code.
- A loosening is recorded in blueprint with the owner's yes, never in a tool's own config or an inline comment, and never
  hard-coded in blueprint.
- Missing packages get installed; failing code gets fixed.
- New ignores are refused at once, old ones removed step by step. One approval names one rule in one file.
- Checks run only what a change affects. Hidden source code is found.

## Every code file belongs to a module (`shelf-qoh5.2`)

- Code: a tracked file with a code ending (`.py`, `.sh`, `.js`, `.ts`) or a shebang line. Contents are not guessed at.
- Hidden folders get no rules of their own: the language decides.
- A code file in no `[[module]]` fails the check, on every run. Three answers: a module (no project file needed), an
  exception with a reason and a revisit date, or delete it.
- `[[module]]` is the one list of project roots; rows do not discover their own.
- Untested: whether a module without a project file, or inside a hidden folder, is really linted. Prove it first.

## Order

`qoh5.1` new-ignore refusal, `.2` modules, `.3` tool settings, `.4` unforgeable yes, `.6` old ignores, `.5` affected-only,
`.7` release and consumers. One writer on `packages/blueprint` at a time.

## Done already

- shelf PR 615, 616: sibling cycles refused, with no tool-level way around.
- shelf PR 617: parent-path lint paths are linted; folders in a package need `__init__.py`.
