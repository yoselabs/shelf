# Roadmap re-rank, 2026-12-22

Source: fable-systemic-review-2026-12-22.md 6.1-6.4; ids from roadmap-beads-2026-12-22.md. Epic: shelf-nbmm.221.

## New beads

| id | title | P |
|---|---|---|
| shelf-nbmm.221 | Systemic plan: Fable top ten (2026-12-22) | P1 |
| shelf-nbmm.221.1 | T1 Replay of a candidate ref on fda, ogy, a2kay gates the tag | P1 |
| shelf-nbmm.221.2 | T2 Replay record decides patch or minor; a minor ships with one owner card | P1 |
| shelf-nbmm.221.3 | T3 Spike: engine out of the consumer environment | P1 |
| shelf-nbmm.221.4 | T4 Exceptions: show, delete dead, split into fact / debt / disagreement | P1 |
| shelf-nbmm.221.5 | T5 Fix the two rows excepted everywhere | P1 |
| shelf-nbmm.221.6 | T6 One deletion PR (6.3 one-liners) | P2 |
| shelf-nbmm.221.7 | T7 No silent fallback; failure output an agent can read | P2 |
| shelf-nbmm.221.8 | T8 Declared step with limits | P2 |
| shelf-nbmm.221.9 | T9 Fix the law and bound the queue | P2 |
| shelf-nbmm.221.10 | T10 Fleet: each repo in or out, then replay opens the PRs | P2 |
| shelf-nbmm.221.11 | Yank list: a known-broken tag cannot be adopted | P2 |
| shelf-nbmm.221.12 | Parse the three real consumers' .config/blueprint.toml in the shelf suite at every commit | P2 |
| shelf-nbmm.221.13 | Automatic row-defect signal: excepted in two repos (tools/fleet_report) | P2 |
| shelf-nbmm.221.14 | Measure owner-minutes spent vs saved; work-in-progress limit for blueprint beads | P2 |
| shelf-nbmm.221.15 | apply: tool-version ordering, pins move first then anything using the tools | P2 |
| shelf-nbmm.221.16 | Move tasks_board/ (499 lines) out of blueprint into its own package | P3 |
| shelf-nbmm.221.17 | Turn shell stack rows beyond shellcheck off until the standard is defined | P3 |
| shelf-nbmm.221.18 | Remove legacy config locations and the 727-line shebang_bases.toml once the fleet is on one minor | P4 |
| shelf-nbmm.221.19 | Freeze (do not extend) relay, survey, friction_bead | P4 |
| shelf-nbmm.221.21 | Owner call: tools.base-ui as a failing row (ADR 0041) | P3 |
| shelf-nbmm.221.20 | Owner rulings needed (5) | P1 |

## Re-ranked

| ref | bead id | old P | new P | note |
|---|---|---|---|---|
| A1/A5 | shelf-81y4.2 | P1 | P1 | replay of a candidate ref is the one release mechanism (priority unchanged); folded into T1 shelf-nbmm.221.1 |
| A2 | shelf-nbmm.215.1 | P1 | P1 | replay of a candidate ref is the one release mechanism (priority unchanged); folded into T1 shelf-nbmm.221.1 |
| A3 | shelf-nbmm.215.2 | P1 | P1 | replay of a candidate ref is the one release mechanism (priority unchanged); folded into T1 shelf-nbmm.221.1 |
| L3 | shelf-nbmm.220.3 | P1 | P1 | the replay record is the transparency that matters now (priority unchanged); folded into T1 shelf-nbmm.221.1 |
| A6 | shelf-nbmm.215.4 | P2 | P1 | replay record decides patch or minor; ADR 0018 warn-first premise was false; folded into T2 shelf-nbmm.221.2 |
| A12 | shelf-nbmm.215.8 | P2 | P1 | one root (R2), one spike, under-ranked and split before; folded into T3 shelf-nbmm.221.3 |
| D1 | shelf-nbmm.217.1 | P2 | P1 | one root (R2), one spike, under-ranked and split before; folded into T3 shelf-nbmm.221.3 |
| D2 | shelf-nbmm.217.2 | P2 | P1 | one root (R2), one spike, under-ranked and split before; folded into T3 shelf-nbmm.221.3 |
| D5 | shelf-nbmm.217.5 | P2 | P1 | one root (R2), one spike, under-ranked and split before; folded into T3 shelf-nbmm.221.3 |
| D9 | shelf-nbmm.217.9 | P3 | P1 | one root (R2), one spike, under-ranked and split before; folded into T3 shelf-nbmm.221.3 |
| C11 | shelf-nbmm.218.9 | P3 | P1 | one root (R2), one spike, under-ranked and split before; folded into T3 shelf-nbmm.221.3 |
| B1 | shelf-nbmm.216.1 | P1 | P1 | exceptions cliff 2027-01-31; show them first (priority unchanged); folded into T4 shelf-nbmm.221.4 |
| B2 | shelf-nbmm.216.2 | P1 | P1 | exceptions cliff 2027-01-31; delete the dead (priority unchanged); folded into T4 shelf-nbmm.221.4 |
| C2 | shelf-nbmm.208 | P2 | P1 | row excepted everywhere; fix the row; folded into T5 shelf-nbmm.221.5 |
| C1 | shelf-nbmm.218.1 | P2 | P1 | layout.service-structure is a ratchet for every repo; folded into T5 shelf-nbmm.221.5 |
| C3 | shelf-nbmm.218.2 | P2 | P1 | shell stack rows excepted everywhere; fix the row; folded into T5 shelf-nbmm.221.5 |
| D4 | shelf-nbmm.217.4 | P1 | P2 | no silent fallback; small, removes a lie; folded into T7 shelf-nbmm.221.7 |
| L2 | shelf-nbmm.220.2 | P1 | P2 | no silent fallback; small, removes a lie; folded into T7 shelf-nbmm.221.7 |
| A13 | shelf-nbmm.215.9 | P2 | P2 | no silent fallback; small, removes a lie (priority unchanged); folded into T7 shelf-nbmm.221.7 |
| A7 | shelf-nbmm.106 | P2 | P2 | declared step with limits (priority unchanged); folded into T8 shelf-nbmm.221.8 |
| A7 | shelf-nbmm.152 | P2 | P2 | declared step with limits (priority unchanged); folded into T8 shelf-nbmm.221.8 |
| C7 | shelf-nbmm.218.6 | P2 | P2 | declared step with limits (priority unchanged); folded into T8 shelf-nbmm.221.8 |
| C8 | shelf-81y4.3 | P2 | P2 | declared step with limits (priority unchanged); folded into T8 shelf-nbmm.221.8 |
| B6 | shelf-nbmm.216.5 | P2 | P2 | fix the law and bound the queue (priority unchanged); folded into T9 shelf-nbmm.221.9 |
| B7 | shelf-81y4.7 | P2 | P2 | fix the law and bound the queue (priority unchanged); folded into T9 shelf-nbmm.221.9 |
| E5 | shelf-nbmm.6 | P3 | P2 | fleet in or out, then replay opens PRs; folded into T10 shelf-nbmm.221.10 |
| D3 | shelf-nbmm.217.3 | P2 | P2 | keep P2; piece of T1 (replay), see T1 (priority unchanged); folded into T1 shelf-nbmm.221.1 |
| D6 | shelf-nbmm.217.6 | P2 | P2 | keep: small, removes a lie (priority unchanged) |
| D11 | shelf-nbmm.217.11 | P2 | P2 | mise trust hygiene stays P2 (58 scratch trust entries) (priority unchanged) |
| A4 | shelf-nbmm.215.3 | P1 | P3 | fixtures are the mechanism that failed; replay supersedes, keep one regression test per found defect |
| A8 | shelf-nbmm.215.5 | P2 | P3 | not on the top ten |
| A10 | shelf-nbmm.215.7 | P3 | P3 | not on the top ten (priority unchanged) |
| B3 | shelf-nbmm.216.3 | P1 | P3 | enforcing before repair turns 20 waivers into red repos; blocked by T4 and T5 |
| C4 | shelf-nbmm.218.3 | P2 | P3 | not on the top ten |
| C10 | shelf-nbmm.218.8 | P3 | P3 | not on the top ten (priority unchanged) |
| B4 | shelf-nbmm.60 | P2 | P3 | delete one mechanism, do not design a merged one; superseded by T4; folded into T4 shelf-nbmm.221.4 |
| B5 | shelf-nbmm.216.4 | P1 | P3 | weak form of the idea; declarations and ratchets remove the dates; superseded by T4; folded into T4 shelf-nbmm.221.4 |
| L1 | shelf-nbmm.220.1 | P1 | P4 | parked per Fable 6.4 (premature or busywork now) |
| L4 | shelf-nbmm.220.4 | P2 | P4 | parked per Fable 6.4 (premature or busywork now) |
| L5 | shelf-nbmm.220.5 | P2 | P4 | parked per Fable 6.4 (premature or busywork now) |
| L6 | shelf-nbmm.220.6 | P2 | P4 | parked per Fable 6.4 (premature or busywork now) |
| L7 | shelf-nbmm.220.7 | P2 | P4 | parked per Fable 6.4 (premature or busywork now) |
| L8 | shelf-81y4.6 | P2 | P4 | parked per Fable 6.4 (premature or busywork now) |
| L9 | shelf-nbmm.220.8 | P3 | P4 | parked per Fable 6.4 (premature or busywork now) |
| L10 | shelf-nbmm.220.9 | P3 | P4 | parked per Fable 6.4 (premature or busywork now) |
| A9 | shelf-nbmm.215.6 | P2 | P4 | parked per Fable 6.4 (premature or busywork now) |
| A11 | shelf-81y4.8 | P2 | P4 | parked per Fable 6.4 (premature or busywork now) |
| A14 | shelf-nbmm.215.10 | P2 | P4 | parked per Fable 6.4 (premature or busywork now) |
| D7 | shelf-nbmm.217.7 | P3 | P4 | parked per Fable 6.4 (premature or busywork now) |
| D8 | shelf-nbmm.217.8 | P3 | P4 | parked per Fable 6.4 (premature or busywork now) |
| D10 | shelf-nbmm.217.10 | P3 | P4 | parked per Fable 6.4 (premature or busywork now) |
| D12 | shelf-nbmm.211 | closed | closed | closed bead, left alone |
| E5/E1 | shelf-nbmm.219.1 | P3 | P4 | parked per Fable 6.4 (premature or busywork now) |
| E5/E2 | shelf-nbmm.219.2 | P3 | P4 | parked per Fable 6.4 (premature or busywork now) |
| E5/E3 | shelf-nbmm.219.3 | P3 | P4 | parked per Fable 6.4 (premature or busywork now) |
| E5/E4 | shelf-nbmm.219.4 | P3 | P4 | parked per Fable 6.4 (premature or busywork now) |
| E5/E6 | shelf-nbmm.219.5 | P3 | P4 | parked per Fable 6.4 (premature or busywork now) |
| E5/E7 | shelf-nbmm.219.6 | P3 | P4 | parked per Fable 6.4 (premature or busywork now) |
| E5/E8 | shelf-nbmm.219.7 | P3 | P4 | parked per Fable 6.4 (premature or busywork now) |
| E5/E9 | shelf-nbmm.219.8 | P4 | P4 | parked per Fable 6.4 (premature or busywork now) (priority unchanged) |
| E5/E10 | shelf-nbmm.219.9 | P3 | P4 | parked per Fable 6.4 (premature or busywork now) |
| C5 | shelf-nbmm.218.4 | P2 | P4 | parked per Fable 6.4 (premature or busywork now) |
| C6 | shelf-nbmm.218.5 | P3 | P4 | parked per Fable 6.4 (premature or busywork now) |
| C9 | shelf-nbmm.218.7 | P3 | P4 | parked per Fable 6.4 (premature or busywork now) |
| C12 | shelf-81y4.4 | P3 | P4 | parked per Fable 6.4 (premature or busywork now) |
| C13 | shelf-nbmm.218.10 | P2 | P4 | parked per Fable 6.4 (premature or busywork now) |

## Not listed, left unchanged

Epics E1-E6 (shelf-nbmm.215-.220), stray duplicate epic shelf-nbmm.214, and the roadmap epic E5 (.219) itself: no target given. D12 (.211) is closed: skipped. A14 mapped to shelf-nbmm.215.10 (the instruction said 81y4.5). Dependencies: B3 blocked by T4 and T5; D3 and T2 depend on T1; folded beads carry a relates_to link to their T#.

## Failed

- Initial create of the base-ui bead as type decision was refused (missing sections); recreated as a task (shelf-nbmm.221.21).
- D3 (shelf-nbmm.217.3) blocking edge on T1 refused: a relates-to link already exists; a comment records the dependency instead.
