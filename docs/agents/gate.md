<!-- rendered by `blueprint gate render` sha256=24fcb53c26d3ea79: never edit -->
# The gate

One command decides done: `just check`. Humans, agents and hooks call the same one.

- Bare: no `|`, no `>`. Start once; slow → background. Wait for its completion notice; do not poll the log.
- Green prints one line: read nothing. Red lists the failing steps with their log paths → read that log, don't re-run. `GATE_VERBOSE=1` restores the per-step lines.
- `just preflight` after writing the first implementation file and again before reporting: the gate's quick steps (lint, types, size, import contracts, the repo's whole-repo rule scans, the blueprint audit) at once, about a minute, no gate slot. The same recipes the gate runs; a pass is recorded, so `just check` skips that step on the same inputs. Green here is not done: `just check` still decides.
- `just check-all` (every test, coverage floor) → only before a release tag.

## One run per tree

A green `just check` records its tree (a receipt, shared by every worktree of the checkout). Every later run on that tree starts nothing: the pre-push hook, a second `just check`, another worktree. Only steps that read more than the tree rerun. No hook runs the gate on a merge or pull.

- Commit, then push: never re-run `just check` "to be sure". An edit or a merge is a new tree → one run on it.
- A tree no receipt names, a merged one included, gets the full gate at the push.
- A push of only tags (`git push origin pkg-vX.Y.Z`) runs no code gate: the pre-push entry runs the workspace's `tools/tag_check/tag_check.py --tags` (the tag's commit declares the version its name says); a repo without that script runs nothing. A tag plus a branch runs the full gate.

## Never bypass

| forbidden | do instead |
|---|---|
| `git commit --no-verify`, `git push --no-verify`, `SKIP=<hook>` | Fix the failure. Wrong check → change it in its own reviewed commit |
| Deleting or weakening a test to go green | Fix the code; a test goes only with proof it guards nothing |
| Inline suppression | Fix the finding; else `blueprint exception add approval`, ask the owner in chat, then `blueprint exception yes <id> --said "<their words>"` |
| "It fails on main too" | Still not done: fix it, or open a bead and tell the owner |
| `just check` piped or redirected (`\|`, `>`) | Bare. Slow → background |

Only the owner may bypass.

## After a clone

In order, as plain commands (before `mise trust` every mise shim refuses, uv and just included):

1. `mise trust --yes && MISE_IGNORED_CONFIG_PATHS="$HOME/.config/mise" mise install --locked`
2. The stack's sync (python: `uv sync --locked`)
3. Beads repo: `bd bootstrap`
4. `prek install -c .config/pre-commit-config.yaml`

One command does all four, idempotent and timed per stage: `sh .config/blueprint/workspace-init` (a repo with a mise config or beads; the SessionStart hook and delegate workers run it). An untrusted mise config gets a diagnosis and exit 3 before anything changes; `mise trust` stays the owner's yes.

After a pin bump: `just tools`.

## No CI

GitHub Actions configuration requires an owner-approved `[[override]] id = "gate.no-ci"` scoped to each workflow or action file; otherwise delete it. The local gate stays mandatory → `just check` before every push, never skip the hook. A workflow exception replaces no local check.

## Exceptions

`blueprint exception add override <row> --reason "<why>" --expires YYYY-MM-DD` (or `--adr <decision>`).
Ask the owner in chat, one question per exception; record only their actual words with `blueprint exception yes <id> --said "<their words>"`.
`blueprint exception list` names records and states; `blueprint exception no <id>` removes a record. Never type an exception record.
