# any-land

## 0.1.1

- A failure that names no tests is rerun once before any task is blamed (a plain command checker could blame an innocent task for a flaky test).
- A red tip is not retried until a new submission arrives (the same queue no longer re-runs the same checks on every step).
- A revert that cannot apply cleanly now returns `revert_failed` and leaves the branch alone; it used to raise out of the git call.

## 0.1.0

- First version: `Integrator` (open_feature, submit, step, status, events, revert, sync, pause, resume, close_feature), `CommandChecks`, policy file, journal, `any_land.testing.RuleChecks`.
