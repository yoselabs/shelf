# any-tracker: changelog

AI-facing only: one line per contract-shape change, arrow notation.

- 0.1.0: first release: `Tracker` protocol (`list`, `create`, `update`, `close`, `reopen`, `comment`, `history`), `plan(wanted, held, policy)` -> `Plan` of `Create | Rewrite | Close | Reopen | Warn`, `apply(tracker, plan)` -> `Done`s or `ApplyError`, `any_tracker.beads.BeadsTracker`, `any_tracker.testing`
