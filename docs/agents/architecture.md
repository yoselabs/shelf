# Architecture

Layers: declared once, in one place, enforced by a tool that fails the gate. Prose-only is not a rule.

## Layers

| layer | holds | may depend on | enforced by |
|---|---|---|---|
| packages | the shelf's software, one concept per package | the standard library, third-party libraries, and sibling packages they declare | `lint-imports` (`just arch`): the `forbidden` contract bars every consumer app, `independence` bars undeclared sibling edges; ruff TID251 bars consumer imports in `packages/*/tests` |
| tools | the shelf's own scripts: onboarding, catalog, gate helpers | the standard library and `packages/blueprint` | `tools/arch_rules/arch_rules.py` via `tests/test_arch_rules.py` |
| consumer apps | live in their own repos and import packages | anything | nothing here: the arrow only points from apps to packages |

## Rules

- **Core is framework-free**: no UI, engine, web, database or OS API in the layer holding the rules.
- Dependencies point inward only: shell → core, never the reverse.
- Wire in one **composition root**; the core receives what it needs.
- The layer map lives in one place the tool reads (`[tool.importlinter]` in `pyproject.toml`); never restate it in prose.
- Banned APIs (clock, random, global state, network in the core): one list, a reason per entry:
  `[tool.ruff.lint.flake8-tidy-imports.banned-api]`, run by `ruff check`.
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

Edit the map and the enforcer config together (an exhaustive `layers` contract fails on an unlisted module → place a new module
on purpose) → plant a forbidden edge, see the gate fail, remove it → record an ADR.
