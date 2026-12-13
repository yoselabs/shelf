# blueprint next (proposal, not accepted)

Epic: `shelf-nbmm`. Status: proposal until the owner accepts it. Evidence: [evidence/](evidence/). Opened 2026-12-13.

## Why

Owner intent 2026-12-13: upgrade blueprint to the latest version and just run it; far fewer files and configs per consumer;
customizations are either "blueprint is wrong" (reasoned, expiring) or "this repo legitimately differs" (durable); a feedback
loop from consumer pain to a release and back. Audit verdict (Astra, 2026-12-13): 0.43.7 is a standards checker with a partial
installer, not an upgrade-and-run product.

## What blueprint next is

1. One explicit upgrade invocation (through uvx) selects the newest reviewed release and reads the consumer's real state.
2. Blueprint owns the standard, tool versions, migration knowledge, generated configuration and verification.
3. Consumers own the application, durable facts and individually justified, expiring exceptions.
4. An authorized upgrade repairs deterministically, preserves local work, runs the local gate and is a no-op on a rerun.
5. Every standard deficiency has a traceable route: consumer evidence, shelf bead, release, consumer retry.

## Scope

| repo | treatment |
|---|---|
| shelf | applied |
| a2kay, iorlas-delegate | applied in a fresh worktree from fetched `origin/main`, PR left for the owner; main checkouts untouched |
| ogy | assess only, scratch clone, never adopted (active development) |
| a2web, homelab | out: frozen by the owner |

## Measured today

| fact | number |
|---|---|
| a2kay 0.43.4 to 0.43.7 | check green, no new red row, `gate render` changed nothing; hand work: 49 repeated tag pins, +151/-150 with `uv.lock`, 302 s wall (89 s commands) |
| byte-identical across a2kay, ogy, shelf | 7 `docs/agents` files (450 lines per repo); `.codex/*` identical in all 4 |
| identical modulo repo name | 0 files |
| boilerplate lines | a2kay 3036, ogy 2162, delegate 4041 (3566 mise locks), shelf 4727 |
| convergence epic `shelf-iw1e` | 0 of 6 consumers on the latest tag (2026-12-09) |

## Phases

| phase | slices (bead) | needs owner |
|---|---|---|
| 1 state and bootstrap | 1.1 `.1` safe migration; 1.2 `.2` one `blueprint.toml` location; 1.3 `.3` cold-clone bootstrap | ADR 0024 (`.17`) before replacing mise |
| 2 upgrade operation | 2.1 `.4` one migration plan; 2.2 `.5` idempotent upgrade verb; 2.3 `.6` tool currency | ADR 0018 (`.18`) if the engine is isolated |
| 3 footprint | 3.1 `.7` customization model; 3.2 `.8` shared-base pilot; 3.3 `.9` thin justfile | ADR 0004 and 0029 (`.16`) |
| 4 consumers and loop | 4.1 `.10` plugin-repo shape; 4.2 `.11` convergence run; 5 `.12` feedback loop | none |
| found defects | `.13` override turns NOT_CHECKED into a pass; `.14` clean-clone stall; `.15` reports ignore wording | none |

First release worth calling blueprint next: one real upgrade, one repaired defect, one preserved customization, one empty rerun.
Bundle distribution comes after that proof, not before.

## Not now

Replacing mise with uvx for all tools (no demonstrated path); universal config inheritance (tools differ); generating everything
into ignored storage (breaks fresh-clone discovery). Reasons in [design.md](design.md).
