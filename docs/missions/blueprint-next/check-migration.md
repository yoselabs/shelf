# Migrating a hand-written `check` to the rendered gate (shelf-nbmm.106)

Row `gate.check-managed` fails when the repo's own justfile (or a file it imports) declares `check`. No override excuses it.
`blueprint` lists the fix in the Plan as a diff (covered by the digest); `blueprint apply --approve DIGEST` makes it.

## What the fix does

- Writes the rendered parts (`.config/blueprint/*.just`) the repo lacks, imports them from the justfile.
- Deletes the `check` recipe (its comment and attributes with it). Every other recipe stays.
- Names, in the row's evidence, each recipe the old `check` ran that the rendered gate lacks: those need a home below.

## Where a customisation goes

| the old check had | now |
|---|---|
| a step (a recipe of the repo) | `[tool.blueprint.gate] steps = ["name"]`: gated by its inputs, skipped when unaffected |
| one more thing, always run | `check-extra: other-recipe` in the justfile (the declared extension point) |
| other paths for lint or spelling | `[tool.blueprint.gate] lint-paths`, `spell-paths` |
| a command that writes committed files | `[[tool.blueprint.gate.generated]]` |
| a step that must run on any change | declare it wide in `step-inputs.toml` with its reason |
| everything, before a tag | `[tool.blueprint.gate] release-gate = true`: `just check-all` |

## python-uv core + node console + shell scripts (the delegate shape)

1. `blueprint` (the Plan lists `fix gate.check-managed`), then `blueprint apply --approve <digest>`.
2. The python and shell steps come from the rendered parts; the console is a node module: `blueprint gate render` writes its part.
3. Port what the evidence named: `steps = [...]` in pyproject for each, or `check-extra`.
4. `uv run blueprint gate render --check`, then `just check`.

Not automated: moving a repo's own step into pyproject (an owner or agent edit; the diff shows what the old `check` ran).
