<!-- rendered by `blueprint gate render` sha256=c6d88b83b74f3a12: never edit -->
# Issue tracker: beads

Issues and specs: beads (`bd`), a local Dolt database synced through the git remote.

- Never hand-edit `.beads/issues.jsonl`. Never `bd edit` (opens an editor).
- `bd` tracks work only, never project memory (no `bd remember`).

## Operations

| operation | command |
|---|---|
| Create | `bd create --title "..." --description "..." --type task\|bug\|feature\|epic --priority 0-4`; criteria in `--acceptance`, design notes in `--design` |
| Read | `bd show <id>` (`--json` to parse) |
| List | `bd list --status open --json`; filter `--label`, `--type`, `--parent` |
| What is workable | `bd ready` (open, unblocked, unclaimed) |
| Claim | `bd update <id> --claim`, the session's first write |
| Comment | `bd comments add <id> "..."` |
| Label | `bd label add <id> <label>` / `bd label remove <id> <label>` |
| Close | `bd close <id> --reason "..."` |
| Link to a decision | `bd update <id> --spec-id docs/adr/NNNN-slug.md` |
| Provenance | `bd update <id> --set-metadata branch=<name> --set-metadata commit=<sha>` |
| Sync remote over SSH | `bd dolt remote remove origin && bd dolt remote add origin git+ssh://git@github.com/<owner>/<repo>.git --allow-git-origin` (the flag: bd refuses a remote matching the git origin); pre-push fails if the push does not land |
| Supersede | `bd dep add <new> <old> --type supersedes`; never delete the old bead |

## Specs and tickets

| artefact | in beads |
|---|---|
| A spec | one bead, `--type epic`, the spec as description |
| A ticket | one bead per ticket, `--parent <epic id>`; each blocking edge `bd dep add <ticket> <blocker> --type blocks`, blockers created first |
| Fetch a ticket | `bd show <id>` |
| Map of open questions | an epic bead: notes, decisions so far, fog. Children: tickets labelled `wayfinder:<type>`. Frontier: `bd ready --parent <map id>`. Resolve: comment, close, `bd update <map id> --append-notes "..."` |

## Triage roles

| role | in beads |
|---|---|
| needs-triage | label `needs-triage` |
| needs-info | status `blocked` + a comment naming what is missing |
| ready-for-agent | status `open`, no open blocker (shows in `bd ready`) |
| ready-for-human | label `ready-for-human` |
| wontfix | `bd close <id> --reason "wontfix: ..."` |
| category | `--type bug` / `--type feature` |

## Not ready, three kinds (never collapse them)

- Blocked by a bead → `bd dep add ... --type blocks`.
- Shelved → `bd defer <id> --reason "<trigger>"`.
- Waiting on a person or access → `--status blocked` + a comment.

## Config traps

- Every bead still to start (open or blocked) needs acceptance criteria (`just beads-lint` in the gate). An idea without
  criteria → deferred (`bd defer`), not open. Claimed work is past that gate.
- `bd config set` edits the tracked `.beads/config.yaml`; a `git checkout` silently reverts it → read back with `bd config get <key>`.
- In a worktree `bd` uses the main checkout's `.beads` database (correct: one database for all worktrees). Never set
  `BEADS_DIR` to a worktree's `.beads`, never `bd init` or `bd bootstrap` there: bd makes a private, empty database (auto-push
  warns `remote 'origin' not found`; its beads die with the worktree). Before the first write, `bd where` must name the main
  checkout's `.beads/embeddeddolt`; `backlog.worktree-database` fails the audit when a worktree holds its own.
- Hooks are prek's, not bd's ([gate.md](gate.md)).
