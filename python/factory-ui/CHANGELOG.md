# factory-ui: changelog

AI-facing only: one line per contract-shape change, arrow notation.

- 0.1.0: first release: `page_dir() -> Path`, `snapshot_schema() -> dict`, `event_schema() -> dict`.
- 0.2.0: the built page gains the Features and Review tabs (ui-feature, ui-review); the page reads `api/features`, `api/features/<id>`, `api/features/<id>/evidence/<tip>/<path>` and posts `approve`, `send_back`, `waive`, `look` to `api/intents`; sample data only with `?demo`; `snapshot_schema()` gains `FloorSlot.ticket.feature`.
- 0.2.1: the review page of an accepted feature says nothing is merged yet and shows the commands to merge it (`merge_help`) with a copy button; after Accept the page asks the server again until the feature shows as accepted.
- 0.2.2: Accept, Waive, Looked and Send back carry `tip`, the commit the page was showing; when the server refuses because the feature changed, the page says "This feature changed since you opened it", keeps the comments and offers to load the new version.
- 0.2.3: the built page no longer duplicates its sections when it updates: briefing, stages and transcript replace their content on a repeated mount.
- 0.3.0: the home screen is rebuilt on a UI kit: Your turn, Worth a look and Working, each run once; an answer is chosen, then sent; the page no longer posts `hold_queue` or `park`, and posts `approve` for a gate only when the answer is an approval; `snapshot_schema()` gains optional `HoldQuestion.context`, `.effects`, `.freeText` and `RunLine.pool`, `.can`, `.doing`, `.stopCost`; the kit gallery opens with `?kit`; the shell has three screens (Home, Work, Trials) and a New task door that posts `{kind: "new_task", text}` to `api/intents`; Work is a plan of slots with each run on its named path, and features as rows that open the review; the run panel shows activity by step; limits are shown per plan, grouped by `CapacityLane.harness`, reading optional `windows` and `meters`.
