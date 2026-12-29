---
id: 0042
title: Blueprint installs the standard and restructures every repo to one shape
statement: Blueprint enforces one shape: a missing tool is installed, a foreign one replaced. A declared repo fact or shrink-only baseline is no exception; a disagreement with the standard is, owner-only.
concerns: [stack, gate]
status: accepted
decided_by: owner
updated: 2026-12-28
distilled_into: N/A — direction; each rule becomes audit rows and remediation, tracked as beads under shelf-nbmm
---

# 0042 — Blueprint installs the standard and restructures every repo to one shape

## Decision

- **A missing tool is Blueprint's duty, never an option.** A node project with no coverage tool does not skip the coverage row: it gets one installed (`stack.node.coverage` stays required; a `node --test` project gets `c8 --check-coverage`). The same holds for every role of every stack.
- **One shape for every repo.** A repo is one or more verticals (backend, frontend, a skill, or a single code base under another name) composed under the same layout, with the repo-level files at the root. The rule has no exception by stack, language or repo: where a file belongs is fixed, and a file a repo does not need is removed (a `pyproject.toml` with no Python code base behind it is deprecated).
- **Foreign tools are replaced.** A linter, formatter or runner other than the standard one is removed and the standard one installed. Banned-tool families (`tools.*`) are the mechanism; coexistence is not a state.
- **Enforcement is capital-E.** Adopting a Blueprint version on a repo, one that had Blueprint or not, restructures the repo to the standard unless the change is crazy expensive, dangerous or makes no sense.
- **Every exception is the owner's.** An exception is confirmed by the owner each time (an agent never grants one), carries a reason and an expiry, or becomes a named rule in the standard when the case is lasting. The `[[tool.blueprint.waivers]]` 90-day ceiling (ADR 0018) stays.
- **The owner approves in chat; the agent records it by command.** Ask one question per exception, then use `blueprint exception yes <id> --said "<their words>"`. Agents never claim a yes that was not given; the record quotes it. New or widened claims need a non-empty quote bound to the current claim. Existing default-branch records remain valid.
- **A ratchet baseline is no exception (owner 2026-12-22, replaces the 2026-12-18 rule).** A `[[ratchet]]` only shrinks; `baseline = true` freezes today's count of an unfixed backlog and an agent may write it. The rows `gate.ratchets` and `blueprint gate ratchet` still demand `until`, `decided_by = "owner"` and `confirmed_on` until bead shelf-nbmm.221.4 changes them.
- **A declared fact is not an exception.** A fact about a repo's shape (a fixture folder, committed build output) and a shrink-only ratchet baseline are not exceptions: an agent may write them and a row checks they are true. Only a disagreement with the standard is an override, and only the owner grants it.

Why: owner 2026-12-16 ("not an option that a node project has no coverage tool... it's a duty of Blueprint"; "all projects should look the same, except composed of multiple pieces"; "every exception confirmed by the user").

## Rejected

- Making the coverage row optional when no tool exists: it lowers the standard exactly where the repo is weakest.
- Per-stack carve-outs to the layout: the owner wants one rule for everything.
- A waiver an agent writes on its own: the skill already forbids suggesting one; this makes the owner's confirmation the only way an exception exists.

## History

- 2026-12-16: decided by the owner while closing shelf-nbmm.7. Rows and remediations that do not yet meet it are tracked as beads.
- 2026-12-18: the ratchet baseline named as an exception (shelf-nbmm.134, .137).
- 2026-12-22: owner ruling ("Yes to all four"): a declared repo fact and a shrink-only ratchet baseline are not exceptions; an agent may write them and a row checks they are true. Only a disagreement with the standard is an override, owner-only. The 2026-12-18 bullet is rewritten to match; the rows enforcing the old rule change under shelf-nbmm.221.4.
- 2026-12-28: owner chose approval in chat, recorded by command. This replaces the terminal environment-variable step. Agents ask one question per exception, never claim a yes that was not given, and quote the owner's actual words in the record.
