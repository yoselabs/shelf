# coupling-report corpus summary (bead shelf-a5nk)

Date 2026-12-01. Tool: `coupling-report` 0.1.0 (grimp). Read-only runs; the other repos were not edited and their tests/gates were not run.

> **Everything here is static, an upper bound.** Lazy (function-local) and `TYPE_CHECKING` imports count as edges; `importlib`, string plugin names and path-loaded files are invisible. Counts say where to look, not what runs.

## Corpus

| repo | analysed | modules | import statements | verdict on usefulness |
|---|---|---|---|---|
| shelf | 90+ packages under `packages/*/src` | 537 | 1216 | usable |
| a2kay | `backend/src` `a2kay` | 225 | 1129 | usable |
| a2web | `src/a2web` | 149 | 628 | usable |
| a2peer | `src/a2peer` | 1 | 0 | **skipped as evidence**: the whole package is one 8-line `__init__.py` (report kept, all zero) |
| lifesim | `tools/` (python is build scripts; the product is C#/Unity) | 96 | 4 (real: ~14+) | **tool blind spot**, see below |
| homelab | `tools/` (scripts; no import package) | 45 | 0 | **tool blind spot**, see below |

## Clot counts

| repo | module cycles | folder cycles | hubs (fan-in ≥5) | flat prefix groups | composition roots | contracts with offenders |
|---|---|---|---|---|---|---|
| shelf | 7 | 3 | 21 | 5 | 0 | 49 |
| a2kay | 7 | 11 | 14 | 9 | 13 | 20 |
| a2web | 1 (but 51 modules) | 4 | 12 | 0 | 1 | 16 |
| a2peer | 0 | 0 | 0 | 0 | 0 | 0 |
| lifesim (tools) | 0 (unreliable) | 0 | 0 | 4 (1 false) | 0 | 1 |
| homelab (tools) | 0 (unreliable) | 0 | 0 | 1 (false) | 0 | 0 |

Only shelf, a2kay and a2web carry evidence. Three repos is the whole corpus; lifesim, homelab and a2peer add no clot data.

## Which anti-patterns appear where

| anti-pattern | shelf | a2kay | a2web | note |
|---|---|---|---|---|
| mutual import pair (2 modules) | yes (4: any_gate, convert_md, jsonl_log, verb_cli) | yes (5) | no | cheap to fix, always a split-the-shared-part case |
| import cluster (≥3 modules) | yes (13-module git_porcelain.real*, 5 any_agent.vendors, 5 blueprint) | yes (3-module core, 12-unit services folder cluster) | **yes, 51 modules** in one cluster across actions/domain/fetcher/sites/tiers | a2web is the outlier: one blob |
| fan-in hub | yes (21) | yes (14, top `graph_*` fan-in 22) | yes (12, top `settings` 14) | hubs in all three; most are legitimate leaf utilities (`settings`, `log`, `typed_errors`) with imports 0-1 |
| flat prefix group | yes (5) | yes (9) | no | a2web is already foldered; a2kay `services.graph_*` (6) is the biggest real one |
| composition root | none | 13 (routers.entity reaches 20 units) | 1 (`fetcher`) | follows from a service/router layering; a2kay-specific so far |

## False-positive / noise candidates

| finding | repo | why it is probably not a clot |
|---|---|---|
| `independence` contract with hundreds of imports flagged (a2web 426 on the root) | a2web, shelf | the draft assumes every unit is independent; any layered app breaks it by design. The offender count measures size, not defect. Only the `layers` draft's upward imports (a2web 39) are a candidate list |
| 2 of 51 a2web cluster modules vanish without `TYPE_CHECKING` imports | a2web | measured ad hoc with `grimp.build_graph(exclude_type_checking_imports=True)`: cluster 51 → 49, so TYPE_CHECKING barely explains it (a2web has ~34 TYPE_CHECKING blocks). Lazy imports (126 indented relative imports, mixed lazy and TC) are not separable by grimp, so the 49 stays an upper bound |
| a2kay cycles 7 → 3 without `TYPE_CHECKING` | a2kay | measured the same way. 4 of 7 module cycles exist only through typing imports: false positives for runtime coupling, still real for readers |
| `tools.tests.test_*` as a flat prefix group (49 and 19 modules) | lifesim, homelab | pytest naming convention, not a missing subpackage. Exclude `test_*` prefix groups and test directories |
| fan-in hubs with imports 0 (`settings`, `log`, `packages`) | a2web | leaf utilities; a hub is a clot only when it is also a high importer (a2web `sites` fan-in 6, imports 11; a2kay `services.files` fan-in 10, imports 9) |
| generated code | none seen | no repo in this corpus has generated python in the analysed roots (not tested beyond that) |

## Tool limits found (not fixed)

- **Script folders are invisible.** lifesim and homelab `tools/` are flat directories of scripts that import siblings by bare name (`import gate_plan`, via `sys.path`). grimp accepts only packages as roots (a single-file module raises `NotATopLevelModule`), so `tools.x` is analysed but the sibling imports are not recognised. lifesim shows 4 statements while a grep finds at least 14 sibling imports; homelab shows 0. The zero cycle and hub counts for those two repos mean "not measurable", not "clean". The report does not say so. Proposal for a follow-up bead: detect a root with many modules and no resolved intra-package edges, and print a `not measurable` warning; a real fix needs a bare-name import resolver, which is a bigger bead than this one.
- No crash on any repo; no code fix was made, so no test was added.
- The a2web measurement above used grimp directly (exclude TYPE_CHECKING), which coupling-report does not expose. A flag `--no-type-checking` would let the report show both numbers; proposed, not built.

## Proposed thresholds

Current defaults: mutual = 2 units, cluster = 3, hub fan-in 5, prefix group 3, composition root 4.

| threshold | proposal | evidence |
|---|---|---|
| Cluster of 3+ modules is a clot, report size | keep 3, add severity bands: ≥10 modules = "blob" | a2web 51 and shelf git_porcelain 13 vs a2kay core 3 |
| Mutual pair | report, never fail | shelf has 4, a2kay 5; fixable in minutes each (a2kay `search.fuzzy`↔`search.index`) |
| Hub | fan-in ≥5 **and** imports ≥3 | a2web `settings` fan-in 14, imports 0 is a healthy leaf; a2kay `services.files` fan-in 10, imports 9 is the real hub. Cuts a2web 12 hubs to about 2 |
| Flat prefix group | keep 3 modules, exclude `test_*` | lifesim and homelab `tools.tests.test_*` (49, 19) are noise; a2kay `services.graph_*` (6) is real |
| Composition root | keep 4 units, report only | only a2kay has them (13), a2web 1, shelf 0; one repo of evidence, no gate |
| Drafted `independence` offenders | do not threshold on the count | a2web 426, shelf 49: unbounded by design |
| Typing-only cycles | add the exclude-TYPE_CHECKING count beside each cycle | a2kay 7 → 3, a2web 51 → 49 |

## What this does not justify

- A blueprint row or a skill: three comparable repos, one of which (a2kay) the thresholds were earned from. Protection is earned; this is evidence to wait on, not to enforce. a2web's 51-module cluster is the only new finding, and it was found with no enforcement.
- Any gate threshold: every number is an upper bound.
