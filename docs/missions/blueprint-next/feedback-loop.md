# Feedback loop: friction, shelf bead, release, consumer retry (shelf-nbmm.12)

Rule (owner, 2026-12-19): a gap found in a consumer's config is a blueprint defect. The fix goes into blueprint; the consumer
gets it by upgrading. Nobody hand-edits the rendered files.

The loop steps are [design.md](design.md) "Feedback loop", 1 to 7. This file says what exists, what the smallest loop is, and who
decides what.

## What exists today

| step | exists | where | gap |
|---|---|---|---|
| 1 Capture | run survey (closed answers) | `survey.toml`, `docs/blueprint/survey.md`, written by the skill, no verb | answers are not checked against evidence |
| 1 Capture | friction classes | `relay.FRICTION_KINDS`: engine-defect, template-ergonomics, harness, agent-mistake | none |
| 1 Capture | assessed external feedback | [delegate-feedback-assessment.md](delegate-feedback-assessment.md): items B1 to B12, each mapped to a bead or a verdict | done by hand by one session |
| 2 Identify | consumer, date, checkpoint set | `blueprint relay` block | no row id, no version, no reproduction, no manual effort |
| 2 Identify | one failed row as bead text | `blueprint relay --row ID` (new, this change) | fields that only a human knows are left as `<fill in>` |
| 3 Route | `tl` (task loop CLI) files and searches beads; `bd search` finds a duplicate by row id | `~/.config/task-loop/bin/tl`, `bd` | filing is manual; the dedupe is a search the filer must run (the text says so) |
| 4 Connect | scoped exception with reason and expiry | `[[override]]`, `[[waivers]]` (90-day ceiling); `exemption.py` takes `reason`, `until` | no `bead` field: an exception cannot name the bead that retires it |
| 5 Repair | test first, fix, release | AGENTS.md conventions; `docs/runbooks/release-blueprint.md` (`corpus_diff`, `consumer_smoke`, `release_blueprint bump/tag`) | CHANGELOG lines cite beads by hand |
| 6 Return | consumer's `blueprint` plan shows the stale pin and runs the row again | bare `blueprint`, `apply --approve DIGEST` | a stale exception is reported as dead/unused once its row passes, but nothing links it to the bead or the release |
| 7 Measure | nothing | | no timestamps joined across bead, release tag and exception |

## The smallest loop

One row, end to end, with the pieces that exist plus two small ones.

1. Consumer runs bare `blueprint`; a row fails and the fix is not the consumer's (blueprint defect).
2. `blueprint relay --row ID` prints the bead text (done here). The session adds reproduction and manual effort.
3. Session searches `bd search ID`; comments on a hit, files a new bead otherwise (with `tl`, in the shelf repo).
4. Consumer records the exception with the bead id in its `reason` text (works today, no schema change) and an `until` date.
5. Shelf session fixes it test first, lists the bead in the CHANGELOG line, releases.
6. Consumer upgrades; the row passes; the exception is reported dead; consumer deletes it.

Steps 1, 2, 4 to 6 work today. Not yet built:

- `bead` as a named field of an exception (needed for step 7 and for a check that the bead is closed when the exception stays).
- A row or report line "exception names a closed bead": the retire prompt.

## Agent-decidable (can be built without the owner)

| piece | size | state |
|---|---|---|
| `relay --row ID`: failed row to bead text | small | done, `friction_bead.py`, `tests/test_friction_bead.py` |
| CHANGELOG line cites its bead | convention already used | keep |
| dedupe by `bd search <row id>` | one line in the text | done (in the printed text) |
| `bead` key accepted in `[[override]]` and `[[waivers]]`, shown in the report next to the row | small, needs the exemption shape touched in blueprint and `tools/exemption` | next |
| "exception names a closed bead" check | needs `bd` at check time: audit-only row | after the key exists |

## Owner decisions

| decision | why it is the owner's | recommendation |
|---|---|---|
| Does blueprint file beads itself (call `bd`/`tl`) or only print text | writes to the shelf tracker from a consumer repo; a consumer may have no `bd` or no shelf checkout | print only (this change). Filing stays a shelf-session act. |
| Is `bead` required on every scoped exception | a new refusal for existing consumers; verdict change at release | no warn state exists (ADR 0018): the row fails from the pin bump, a dated waiver waits |
| Where metrics live (time to fix, time to adoption, repeat friction, exception age) | needs a store joining bead dates, release tags and exception dates; `ledger/` is the fitness record | derive from data that exists (bead closed date, tag date, exception `until` and `bead`), no new store; report from `tools/blueprint_fitness` |
| Who confirms "resolved": the originating repo | design.md says so; needs a consumer session per bead | keep; the closing comment names the consumer's passing run |
| Acceptance proof of `.12`: one real ogy gap, scratch clone, intake to retry | needs an ogy assessment run and a release | after the owner picks the gap |

## Not done

- No metrics, no `bead` field, no closed-bead row.
- The acceptance of `.12` (one real gap travelling the whole loop) is not met: only intake is built.
