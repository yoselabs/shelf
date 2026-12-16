---
id: 0041
title: Base UI is the component layer; shadcn/ui earns a warning
statement: Every node code base builds its components on Base UI. A repo using shadcn/ui gets a warning row (tools.base-ui) that says to move; a repo mid-migration accepts it through an expiring waiver.
concerns: [stack, gate]
status: accepted
decided_by: owner
updated: 2026-12-16
distilled_into: blueprint concerns/tools/banned_tools.toml family base-ui (row tools.base-ui)
---

# 0041 — Base UI is the component layer

## Decision

- Component layer for every node code base: **Base UI** (`@base-ui/react`): unstyled primitives, styled in the repo.
- `tools.base-ui` reads a node stack for shadcn/ui: a `shadcn` or `shadcn-ui` dependency or devDependency in any `package.json`, or a `components.json` whose text mentions `shadcn`. Each hit names its file.
- A hit is a warning (⚠️, the owner's to fix, ADR 0018 waiver path), not a hard fail: the text says "move to Base UI". A repo mid-migration accepts it with an `[[tool.blueprint.waivers]]` entry that carries an expiry.
- Not a hit: Radix packages alone, Base UI alone, a `components.json` that never mentions shadcn.

Why: owner 2026-12-15, "we should use base UI in every code base; if we're using shadcn, recommend moving to base UI as a warning". shadcn is a copy-in layer on Radix; it puts generated component source in each repo, so a standard cannot be kept by upgrading a dependency.

## Rejected

- A hard fail: repos already on shadcn would go red on a standard they did not choose; the waiver with an expiry gives the same pressure with a path.
- Detecting a tracked `components/ui/` folder: shadcn-generated, but so is a repo's own folder of that name; `components.json` and the dependency are the evidence the CLI always leaves.
- Naming Radix as a hit: Radix is a legitimate primitive layer and some shadcn variants already sit on Base UI.

## History

- 2026-12-16: decided by the owner on 2026-12-15 (bead shelf-nbmm.79); first release of the row.
