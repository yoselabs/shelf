# any-land

## 0.3.0

- `Integrator(..., exempt=...)`: a caller hook `exempt(clone, merge_base, head, paths) -> paths` that the hold rules do not apply to, called at merge time on the exact commits being merged (`merge_base..head`). Nothing else is exempt, the policy file itself stays held, and with no hook behaviour is unchanged.

## 0.2.0

- Breaking: `open_feature(feature, base_from, base_branch="main")`. The base branch and the policy come from `base_from`, a repository the caller pins (the factory's origin or its own landing clone), never from the source repository's local branches, which a task in a slot can move. `sync` fetches the base the same way. The source repository is read only for `refs/yose/submit/*`.
- An unreadable source or base repository (for example a bad line in its `packed-refs`) raises one `SourceUnreadableError` that names the repository and the repair command.
- Git hardening for the integrator's own calls, and held paths named exactly (quoted names, moved files) (from PR 764).
- A feature name is checked before a worktree is created or removed.
- A task name starting with `@` is refused (`ReservedTaskError`); a sync is marked by a field only `sync()` writes, so a task can no longer skip the hold by being named like a sync.
- Checks run in a throwaway repository (the commit and the base branch fetched into a fresh `git init`, no remote, no shared objects, no link to the integrator's clone), under `<root>/check/`, removed after each check. `Work.check` takes the feature state instead of the policy.
- Known limits: a check that runs unboxed as the same user can still reach any file that user can, so the caller must box it and must not expose `<root>` (the clone lives there). Slots that share one git folder with the source (alternates) are not isolated from each other.

## 0.1.1

- A failure that names no tests is rerun once before any task is blamed (a plain command checker could blame an innocent task for a flaky test).
- A red tip is not retried until a new submission arrives (the same queue no longer re-runs the same checks on every step).
- A revert that cannot apply cleanly now returns `revert_failed` and leaves the branch alone; it used to raise out of the git call.

## 0.1.0

- First version: `Integrator` (open_feature, submit, step, status, events, revert, sync, pause, resume, close_feature), `CommandChecks`, policy file, journal, `any_land.testing.RuleChecks`.
