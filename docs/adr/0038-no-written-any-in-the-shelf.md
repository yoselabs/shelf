---
id: 0038
title: No written Any in the shelf; pyrefly explicit-any is an error
statement: No shelf code or test writes `Any`. pyrefly `explicit-any = error` holds everywhere; a place that truly cannot be typed carries `# pyrefly: ignore[explicit-any]  # boundary: <reason>`.
concerns: [stack, gate]
status: accepted
decided_by: owner
updated: 2026-12-03
distilled_into: blueprint preset.toml pyrefly-errors (explicit-any); `just check` typecheck step
---

# 0038 — No written Any in the shelf

## Decision

- `explicit-any = "error"` in pyrefly, repo-wide, tests included. No per-package `explicit-any = false` block exists; the blueprint preset ships the same row to every consumer.
- Replace `Any` by the narrowest honest type:
  - passthrough value → `object`
  - JSON-shaped data → `dict[str, object]` / `Mapping[str, object]` with a narrowing helper, or one `cast`
  - a known record → TypedDict (functional syntax for mixedCase keys)
  - a collaborator → a Protocol naming only the slice used
  - a value that varies by caller → a TypeVar / generic
- A site that cannot be typed (a foreign library's untyped boundary) takes `# pyrefly: ignore[explicit-any]  # boundary: <reason>`; `unused-ignore` is an error, so a stale one fails.
- Changing `Any` to `object` in a public signature is a breaking type change: minor bump below 1.0, a changelog line `⇒ old ⇒ new`, a ledger delivery row.

Why: `Any` switches the checker off at the exact place a caller depends on, and spreads through every value it touches. Done on 2026-12-03 (shelf-x6ca): about 19 boundary ignores remain, each with its reason.

## Rejected

- A debt ledger of `explicit-any = false` per package, burned down over time: it never reached zero and hid new `Any` behind old.
- A separate "public Any" architecture test: redundant once the checker bans every written `Any`.

## History

- 2026-12-03: decided by the owner ("the shelf bans any written Any"); landed in PRs 296 to 298, releases any-llm 0.13.0, llm-wobble 0.7.0 and 21 packages with type-only breaking changes.
