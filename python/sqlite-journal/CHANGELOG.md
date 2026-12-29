# sqlite-journal — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(see the ledger for why). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

- 0.1.0: new. `SqliteJournal(store: Path | str | sqlite3.Connection)` implements `any_pipeline.Journal`: `append(entry, *, guard)` runs `guard` then inserts in one immediate transaction (guard raising → nothing written, exception propagates); `read(run) -> tuple[Entry, ...]` oldest first. Table `journal(id, run, stage, version, input, value, at)`.
- 0.2.0: needs any-pipeline>=0.6. Table gains `visit INTEGER DEFAULT 1` and `state TEXT DEFAULT 'done'` (added in place to an existing file by `ALTER TABLE`, old rows read as visit 1, done); `read` returns `Entry.seq` = row id; intent and settled rows are separate rows. No change to the constructor or method signatures.
