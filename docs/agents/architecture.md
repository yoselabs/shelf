<!-- rendered by `blueprint gate render` sha256=8f3c5714e4938f51: never edit -->
# Architecture

Layer map: `[tool.importlinter] in python/pyproject.toml; the python/tools/ layer: python/tools/arch_rules/arch_rules.py`. Declared once, enforced by a tool that fails the gate; prose-only is not a rule.

## Repo layout

Python and node code bases:

```text
One language?
  yes -> code at the repo root (a second package -> uv/pnpm workspace at the root)
  no  -> library: python/ + typescript/ ; app: backend/ + frontend/
         (a second package -> workspace inside that folder)
```

## Rules

- **Core is framework-free**: no UI, engine, web, database or OS API in the layer holding the rules.
- Dependencies point inward: shell → core, never the reverse. Wire in one **composition root**.
- Banned APIs (clock, random, global state, network in the core): one list, a reason per entry (Python:
  `[tool.ruff.lint.flake8-tidy-imports.banned-api]`).
- A new edge the map forbids = a design change → ask the owner; edit map and enforcer config together, own commit, record the decision in `docs/adr/`.

## Where code goes

| you are adding | put it | check |
|---|---|---|
| A business rule | core, in the module that owns the concept | core imports no framework |
| A call to the outside (file, network, engine) | an adapter in the outer layer behind a core-owned interface | adapter imports core, not reverse |
| A screen, command or endpoint | the surface layer: parse input, call core, format output; no rules | no rule logic outside core |
| A cross-cutting helper | the lowest layer that needs it; generic → promote it to the shelf | grep the shelf first |
