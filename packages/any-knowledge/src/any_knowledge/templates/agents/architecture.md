# Architecture

Layers: declared once, in one place, enforced by a tool that fails the gate. Prose-only is not a rule.

## Layers

<!-- Agent fills {{layers}}: one row per layer, with the enforcing tool and its config path. -->

| layer | holds | may depend on | enforced by |
|---|---|---|---|
{{layers}}

## Rules

- **Core is framework-free**: no UI, engine, web, database or OS API in the layer holding the rules.
- Dependencies point inward only: shell → core, never the reverse.
- Wire in one **composition root**; the core receives what it needs.
- The layer map lives in one file the tool reads (`{{layer_config}}`); never restate it in prose.
- Banned APIs (clock, random, global state, network in the core): one list, a reason per entry (Python:
  `[tool.ruff.lint.flake8-tidy-imports.banned-api]`, run by `ruff check`).
- A new edge the map forbids = a design change → ask the owner, update the map in its own commit.
- Shared domain terms live in CONTEXT.md and name the code ([domain.md](domain.md)).

## Where code goes

| you are adding | put it | check |
|---|---|---|
| A business rule | core, in the module that owns the concept | core imports no framework |
| A call to the outside (file, network, engine) | an adapter in the outer layer behind a core-owned interface | adapter imports core, not reverse |
| A screen, command or endpoint | the surface layer: parse input, call core, format output; no rules | no rule logic outside core |
| A cross-cutting helper | the lowest layer that needs it; generic → promote it to the shelf | grep the shelf first |

One concept per file ([constitution.md](constitution.md) article 6).

## Changing a layer

Edit the map and the enforcer config together (an exhaustive layers contract fails on an unlisted module → place a new module
on purpose) → plant a forbidden edge, see the gate fail, remove it → record an ADR.
