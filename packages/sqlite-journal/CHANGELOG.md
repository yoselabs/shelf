# sqlite-journal — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(see the ledger for why). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

- 0.1.0: new. `SqliteJournal(store: Path | str | sqlite3.Connection)` implements `any_pipeline.Journal`: `append(entry, *, guard)` runs `guard` then inserts in one immediate transaction (guard raising → nothing written, exception propagates); `read(run) -> tuple[Entry, ...]` oldest first. Table `journal(id, run, stage, version, input, value, at)`.
