<!-- rendered by `blueprint gate render` sha256=4b39bce45cce3c13: never edit -->
# Working with agents

Rules for agents and people, session start to handoff. Not-ready states and `bd` traps: [issue-tracker.md](issue-tracker.md).

## Worktrees: one agent, one checkout

Each session: its own git worktree, its own branch. The main checkout is the owner's. Why: a commit hook hides uncommitted
edits while it runs; another agent's write to the same folder meanwhile is lost and the commit fails.

| step | do |
|---|---|
| start | the harness's worktree mode (Claude Code: `.claude/worktrees/`) or `git worktree add .worktrees/<name> -b <branch>` |
| set up | the stack's sync in the new tree (python: `uv sync`); copy nothing from the main checkout. A new clone (not a worktree) first: `mise trust --yes && MISE_IGNORED_CONFIG_PATHS="$HOME/.config/mise" mise install --locked`, `bd bootstrap` ([gate.md](gate.md)) |
| beads | `bd` uses the main checkout's database; never `bd init` in a worktree |
| hooks | prek hooks install once per repo, run in every worktree; never install per worktree |
| finish | `just check` green in the worktree → on the owner's yes: `git merge origin/main` into the branch, then fast-forward main → `git worktree remove` |
| sync | ≥ daily: merge main in; merge finished slices the same day. No worktree a day out of step with main either way (`agents.worktrees-in-sync`); long task → small merged steps. Behind → `git merge origin/main` (a merge in progress counts). Unmerged work → land it |

Both folders are git-ignored (`agents.worktrees`): no linter, test run or `git add -A` reaches another tree.

## Rules

- Code commit and push only on the owner's explicit yes, per request. One yes ≠ a standing yes.
- Task sync is always allowed, including under "don't push". Push tasks sooner and more often than code; keep auto-push enabled.
- Legwork (search, bulk edits, research reading) → Sonnet-class helpers. Judgement and design stay in the main session.
- Helper brief: the goal, the files, what is ruled out, the provided isolated worktree and branch; relay an owner grant to commit, else "do not commit; return the diff".
- No TODO files, no `TODO` comments, no markdown task lists.
- Project facts → `docs/adr/`, CONTEXT.md or a bead. Never memory files.
- A "done" report names what was run. "Untested" and "not done" are stated, never implied.
- Hand over a branch only with `just preflight` green (includes arch); forbidden to run it → report `preflight not run: <reason>` for the coordinator to run green before accepting.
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
