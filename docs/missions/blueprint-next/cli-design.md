# One adaptive command (bead `shelf-nbmm.115`)

Status: approved by the owner 2026-12-18 ("Approve design"), with one addition: before any approval the command gives the plan and says what it detected.

Owner direction 2026-12-18 (verbatim on `.5` and `.115`): one command that initializes, checks and upgrades by what the repo is; every mutating command has a read-only counterpart that only prescribes; a stale repo is wiped and re-rendered; the only non-compliance is an exception with a reason; a hand-edited rendered file is never overwritten silently.

## The pair

| command | writes | does |
|---|---|---|
| `blueprint` | never | detects the state, prints what is wrong and what to do, and the preview of what `apply` would write, with a digest |
| `blueprint apply --approve DIGEST` | yes | writes exactly the preview that digest names; prints what is left as prescriptions |

State is detected, never chosen:

| state | detected by | `blueprint` prints |
|---|---|---|
| new | no `.config/blueprint.toml` (or legacy place) and no rendered header in the repo | what it found (stacks, services), the files `apply` would write |
| current | config present, the full render equals what is on disk | failing rows with prescriptions; nothing to write |
| stale | config present, the full render differs from disk | the files that would change, hand-edited ones marked "would lose", plus failing rows |

No version number and no version gap. Render is deterministic, so "stale" is the diff itself: a repo one release behind and a repo ten releases behind take the same path. An old repo is not migrated step by step; its rendered files are rewritten from the current templates.

## What `blueprint` prints, in order

1. **State:** new, current or stale, one line.
2. **Detected:** what the repo is, so the owner can check the guess before approving: each service with its path (`.` for a single service) and stack, the package manager and lock files found, tools declared and where they come from, git state (clean or not, hooks installed), exceptions in effect with their expiry, rendered files by status (untouched, hand-edited, no header).
3. **Plan:** the files `apply` would write or change (hand-edited ones under "would lose" with the diff), the commands it would run, then the rows it cannot fix, by who acts: auto (apply does it), agent (prescription for an agent), owner (a decision).
4. **Not run:** one line, `98 pass, 0 fail, 24 not run (17 audit-only, 6 no standard, 1 override)`.
5. **Next:** the exact command, `blueprint apply --approve <digest>`, or "nothing to do".

A wrong detection is therefore visible before anything is written, and the owner fixes it in `.config/blueprint.toml` (`[[module]]`) and reruns the same command.

## What a run touches

| kept (the repo's own) | rewritten (blueprint's own) |
|---|---|
| `.config/blueprint.toml` values, `[agents]` slots, `[[module]]`, exceptions with reason and expiry | rendered files with the header: `docs/agents/*`, the AGENTS.md managed block, `justfile` parts, gate inputs, hook config |

A rendered file is told apart from a hand edit by its header: the body hash equals the header hash, so it is untouched and is overwritten silently, whatever blueprint version made it. A different hash means a hand edit: the preview shows the diff under "would lose", and `apply` still writes only with the digest of a preview that showed it. No header: compare with the former renders (`shebang_bases.toml`); a match is adopted, no match counts as hand-written. A damaged hash is never overwritten.

## Old verb to new

| today | becomes |
|---|---|
| `init` | `apply` in state new |
| `check` (`--audit`, `--concern`, `--json`, `--brief`, `--list`) | bare `blueprint`, same flags |
| `plan` | the "who fixes it" grouping inside bare `blueprint`, `--json` |
| `apply ROW --yes` | the install fixes inside `apply` |
| `upgrade --approve DIGEST` | `apply --approve DIGEST` (shelf pins included) |
| `relay` | stays until `.12` decides the feedback loop |
| `gate <step>`, `gate render` | stay: the justfile calls them; not in the user's help |

## Safety kept

- A dirty git tree on a file `apply` would touch stops the run before any write (the recovery copy is git).
- The digest binds the write to the preview the owner read. An agent printing the digest is not the owner's yes; the owner's words are.
- Rows that need an owner decision are prescriptions in the output, never writes.

## Open

- The `blueprint` bare command's exit code: 0 when nothing is failing or stale, 1 otherwise (so a hook can call it).
- The upgrade-defect beads `.59 .56 .57 .46 .52 .42 .58` come from the migration path; re-judge each once the write path is the render path.
