# Session hook scope: unresolved harness signal

Research for shelf-z2e, 2026-12-30. Proposal only; no new audit verdict or hook suppression ships here.

The published [Claude Code hook inputs](https://code.claude.com/docs/en/hooks#common-input-fields)
and [Codex hook inputs](https://developers.openai.com/codex/hooks#common-input-fields) expose session identifiers,
working directories, event names and permission modes. Their SessionStart inputs add lifecycle sources such as
startup and resume. Neither documents an interactive/unattended discriminator for SessionStart or Stop.
Permission mode is permission policy, not evidence of a human attending the session; startup and resume happen
in both kinds of session. An agent type identifies an agent, not whether its caller is attended.

Both harnesses send hook JSON through stdin. Claude Code explicitly runs command hooks in a separate session
without a controlling terminal on macOS and Linux. Testing stdin or `/dev/tty` would suppress interactive
sessions too. Process ancestry, transcript contents and undocumented environment variables are not reliable
contracts. No invented environment variable or TTY heuristic is implemented.

Proposed boundary: have each harness supply documented attendance metadata, or have the coordinator own the
interactive hook registration and install only task-sync hooks into unattended session configuration. The
coordinator must preserve task-sync at SessionStart and Stop in either case. Global hook disabling is unsuitable.
Before implementation, establish how the coordinator can select that registration for each harness without
turning off repository policy hooks or altering another worktree's configuration. Without that contract the
unattended no-op acceptance remains blocked; the current checks and hooks remain in force.

Store routing is separate from attendance. The generated `bd prime --hook-json` and `bd list --status in_progress`
commands inherit `BEADS_DIR`; neither overwrites it. A regression scenario exercises both generated commands with
an explicitly selected store, using a process-boundary fake. This establishes environment forwarding only, not
the installed bd version's store resolution. Codex's `bd codex-hook` and other SessionStart actions still need
their own routing and no-side-effect contract once the attendance boundary is established.

Proposed backlog row: an audit-only `backlog.store-routing` should probe a caller-selected, existing external store
with `bd where`, requiring that its resolved location lies in that store. It must not initialize a store, write
tasks, or change task-sync policy. No selection means `not checked` with the exact probe remedy, never a pass.
Test absent selection, absolute and relative BEADS_DIR, spaces, mismatched resolution, unreadable stores, linked
worktrees and inherited routing through both harnesses. This row would add an unjudged audit result to consumers
without an explicit selection; assess a2kay, ogy, fda-docs-agent and yosefactory before adopting it. It is not
implemented in this change. No auto-push override is proposed: `dolt.auto-push: true` remains mandatory.

No tests, linters, gates or consumer previews were run: the owner's machine timing window prohibits them.
