---
id: 0041
title: Base UI is the engine under every node UI; we promote it
statement: Every node code base builds its components on Base UI. shadcn/ui is styled code copied over an engine and is fine on Base UI; Radix primitives get a promote-Base-UI warning (tools.base-ui), accepted mid-migration through an expiring waiver.
concerns: [stack, gate]
status: accepted
decided_by: owner
updated: 2026-12-16
distilled_into: blueprint concerns/tools/banned_tools.toml family base-ui (row tools.base-ui)
---

# 0041 — Base UI is the engine; we promote it

## Decision

- **Base UI** (`@base-ui/react`) is the engine under the components of every node code base: unstyled primitives, styled in the repo.
- shadcn/ui is not the thing decided against. It is styled code copied on top of an engine; the engine is the choice. shadcn on Base UI is the goal state.
- `tools.base-ui` promotes the engine: a node repo with a `radix-ui` or `@radix-ui/*` dependency gets a warning (⚠️, the owner's, waivable by ADR 0018) naming the package and saying to build on Base UI. Not a hit: Base UI present (with or without shadcn), no Radix, no UI library at all.
- A repo mid-migration accepts the warning with an `[[tool.blueprint.waivers]]` entry that carries an expiry.

Why: owner 2026-12-15 ("we should use base UI in every code base"), sharpened 2026-12-16 ("Base UI is the engine, shadcn is the styled code copied on top of it; we don't warn deprecation, we promote Base UI"). The row therefore reads the engine a repo depends on, never the copy-in layer's name.

## Rejected

- Warning on shadcn: it names the layer, not the engine, and would flag shadcn already on Base UI.
- A hard fail: repos on Radix would go red on a standard they did not choose; the waiver with an expiry keeps the pressure with a path.
- Detecting `components.json` or a `components/ui/` folder: both exist on either engine, so they say nothing about which one is in use.

## History

- 2026-12-16: decided by the owner (bead shelf-nbmm.79); first drafted as a shadcn warning, reframed the same day to promote Base UI over Radix.
