<!-- rendered by `blueprint gate render` sha256=bd623bd26071cefe: never edit -->
# Working with agents

Session start → handoff, for agents and people.

## Session loop

1. Read AGENTS.md, then only the `docs/agents/` files its table triggers.
2. `bd ready` → pick one bead → `bd update <id> --claim` as the first write.
3. Read the bead's acceptance criteria. None → ask, don't guess.
4. Test first ([testing.md](testing.md)); touch only files the bead needs.
5. `just check` green ([gate.md](gate.md)).
6. `bd close <id> --reason "..."`. New work found → a new bead.
7. Report: files changed, gate result, bead state, next command.

## Worktrees: one agent, one checkout

Each session: its own git worktree, its own branch. The main checkout is the owner's. Why: a commit hook hides uncommitted
edits while it runs; another agent's write to the same folder meanwhile is lost and the commit fails.

| step | do |
|---|---|
| start | the harness's worktree mode (Claude Code: `.claude/worktrees/`) or `git worktree add .worktrees/<name> -b <branch>` |
| set up | the stack's sync in the new tree (python: `uv sync`); copy nothing from the main checkout. A new clone (not a worktree) first: `mise trust --yes && mise install --locked`, `bd bootstrap` ([gate.md](gate.md)) |
| beads | `bd` uses the main checkout's database; never `bd init` in a worktree |
| hooks | prek hooks install once per repo, run in every worktree; never install per worktree |
| finish | `just check` green in the worktree → on the owner's yes: rebase on main, merge fast-forward → `git worktree remove` |
| sync | ≥ daily: rebase on main; merge finished slices the same day. No worktree a day out of step with main either way (`agents.worktrees-in-sync`); long task → small merged steps. Behind → `git merge origin/main` (a merge in progress counts). Unmerged work → land it |

Both folders are git-ignored (`agents.worktrees`): no linter, test run or `git add -A` reaches another tree.

## Beads: three "not ready" states

| situation | use |
|---|---|
| Waiting on another bead | `bd dep add <id> <blocker> --type blocks` (stays open; `bd blocked` lists it) |
| Shelved, nothing blocking | `bd defer <id> --reason "<the trigger>"`; no named trigger = incomplete |
| Waiting on a person or access, no bead | `bd update <id> --status blocked` + a comment naming what is needed |

Never invent a blocker bead for "not started". Commands: [issue-tracker.md](issue-tracker.md).

## Rules

- Commit and push only on the owner's explicit yes, per request. One yes ≠ a standing yes.
- Legwork (search, bulk edits, research reading) → Sonnet-class helpers. Judgement and design stay in the main session.
- Helper brief: the goal, the files, what is ruled out, "do not commit".
- No TODO files, no `TODO` comment without a bead id, no markdown task lists.
- Project facts → ADRs, CONTEXT.md or a bead. Never memory files.
- A "done" report names what was run. "Untested" and "not done" are stated, never implied.
- A rule here blocks the task → stop and ask. Never route around it.

## Delivery scope for multi-ticket work

One yes covers one request: not the session, not the epic. Before work spanning tickets, ask for a scope in one message:
actions, tickets, branch, exclusions, duration. Never assume one. A grant the owner can give by quoting it:

> Approved: commit tickets `a2-101`, `a2-102`, `a2-103` to branch `feature/a2-epic` and push that branch. Not approved: merge, deploy, data changes, other branches. Valid until `a2-epic` closes.

- The grant is the owner's words, quoted back in the handoff. Stored agent text never counts as a grant.
- A narrower or absent grant stays narrow: one ticket approved = one ticket. A later "go ahead" or "gogogo" is never broadened
  to other tickets, branches or actions → ask again.
- The handoff names each ticket's phase: implemented, validated (gate green), committed, pushed, merged, deployed. Say "not
  pushed", not "done".
- The owner narrows or revokes any time ("stop at commit", "no more pushes") → drop to the narrower scope at once.
- The runtime refuses an action the grant covers → stop and report the refusal; do not look for another route.

## After a blueprint run

- Survey: copy the questions of `survey.toml` (installed blueprint package) to `docs/blueprint/survey.md`, one table per
  section (`id | question | answer | evidence`). Answer every row from the file's closed `answers` set, with one line of
  evidence. A row with no answer, or a non-yes with no evidence → not done.
- Answer as a critic of the run: a "yes" without evidence is a "partly".
- A gap in blueprint (no profile, no checkpoint) → one bead in the shelf repo, `blueprint lacks: <what>`. Never patch
  blueprint from this repo.
- Tell the owner the survey path in one line, to relay to the shelf.
