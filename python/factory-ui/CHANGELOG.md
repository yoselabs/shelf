# factory-ui: changelog

AI-facing only: one line per contract-shape change, arrow notation.

- 0.1.0: first release: `page_dir() -> Path`, `snapshot_schema() -> dict`, `event_schema() -> dict`.
- 0.2.0: the built page gains the Features and Review tabs (ui-feature, ui-review); the page reads `api/features`, `api/features/<id>`, `api/features/<id>/evidence/<tip>/<path>` and posts `approve`, `send_back`, `waive`, `look` to `api/intents`; sample data only with `?demo`; `snapshot_schema()` gains `FloorSlot.ticket.feature`.
- 0.2.1: the review page of an accepted feature says nothing is merged yet and shows the commands to merge it (`merge_help`) with a copy button; after Accept the page asks the server again until the feature shows as accepted.
