# any-tracker: changelog

AI-facing only: one line per contract-shape change, arrow notation.

- 0.1.0: first release: `Tracker` protocol (`list`, `create`, `update`, `close`, `reopen`, `comment`, `history`), `plan(wanted, held, policy)` -> `Plan` of `Create | Rewrite | Close | Reopen | Warn`, `apply(tracker, plan)` -> `Done`s or `ApplyError`, `any_tracker.beads.BeadsTracker`, `any_tracker.testing`
- 0.1.1: close reasons a linting bd accepts: `GONE` "work item gone" -> "closed by sync: its work item is gone", `DONE` "work done" -> "closed by sync: its work is done" (own-close detection still reads the 0.1.0 strings); `BeadsTracker.create` -> writes acceptance criteria and a `(no description)` placeholder for an empty body (read back as empty); the real-bd lane now runs strict (validation on-create/on-close, require-description)
- 0.1.2: `BeadsTracker` -> refuses a body that is the `(no description)` placeholder (`TrackerError` `failed`; it read back as empty, so every sync planned a Rewrite); `history` -> reads the placeholder back as empty; the strict real-bd lane now proves validation is live (a bare create and a terse close are refused)
