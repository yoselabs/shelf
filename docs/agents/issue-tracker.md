<!-- rendered by `blueprint gate render` sha256=88f5b793eb1302d7: never edit -->
# Issue tracker: beads

Beads (`bd`): a local Dolt database synced through the git remote. Commands: `bd --help`, `bd prime`.

- Never hand-edit `.beads/issues.jsonl`. Never `bd edit` (opens an editor).
- `bd` tracks work only, never project memory (no `bd remember`).
- Task sync is always allowed, including under "don't push" (code only). Keep `dolt.auto-push: true`.
- `uv run --frozen blueprint task-sync` → detached sync, three attempts, 90s each, 2s then 4s backoff; exits afterward.
  Git pre-push/post-merge/post-checkout, SessionStart and Stop schedule it. SessionStart reports failed or pending delivery;
  `--status` reports and retries. State: `.blueprint-sync/<database>.json` beside the resolved database; one worker per database.
  Unchanged local database + success younger than 120s → skip; local writes, stale success or failure → sync.
- bd still auto-pushes synchronously on writes and holds its database lock during transport. The launcher bounds its own
  transport and removes hook waits; it cannot prevent native bd writes or concurrent commands waiting on that lock.
  No continuous sync after retries end: the next hook retries. Resolve reported conflicts or stuck working sets by hand.

## Commands

- Create: `bd create "<title>" --type bug|task|feature --acceptance "<criteria>"`. Claim: `bd update <id> --claim`. Close: `bd close <id> --reason "<what landed>"`.
- Order: `bd dep add <blocked-id> <blocker-id> --type blocks`.
- Found a bug, not fixing it now → create it, with criteria. Never leave it as chat.

## Not ready, three kinds (never collapse them)

- Blocked by a bead → `bd dep add ... --type blocks`.
- Shelved → `bd defer <id> --reason "<trigger>"`.
- Waiting on a person or access → `--status blocked` + a comment.

## Work in progress limit

- At most five beads in progress per label or epic (`bd list --status in_progress --label <label>`). Claim a sixth only after closing, deferring or releasing one.
- Filing is cheap, ruling is not: a new bead is `bd defer`red unless it replaces one closed in the same change.

## Config traps

- Every bead still to start (open or blocked) needs acceptance criteria (`just beads-lint` in the gate). An idea without
  criteria → deferred (`bd defer`), not open. Claimed work is past that gate.
- `bd config set` edits the tracked `.beads/config.yaml`; a `git checkout` silently reverts it → read back with `bd config get <key>`.
- In a worktree `bd` uses the main checkout's `.beads` database (correct: one database for all worktrees). Never set
  `BEADS_DIR` to a worktree's `.beads`, never `bd init` there. Ordinary `bd bootstrap` reuses the main database;
  an explicit `BEADS_DIR` can create a private database whose beads die with the worktree. Before the first write, `bd where` must name the main
  checkout's `.beads/embeddeddolt`; `backlog.worktree-database` fails the audit when a worktree holds its own.
- Remote over SSH: `bd dolt remote add origin git+ssh://git@github.com/<owner>/<repo>.git --allow-git-origin` (bd refuses a remote matching the git origin).
- Hooks are prek's, not bd's ([gate.md](gate.md)).
