# sqlite-backup — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(see the ledger for why). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

- 0.1.0: new. `backup(db, directory, *, keep=7, clock=utc_now, min_bytes=4096) -> Path | None` (None: today's exists); `restore(db, directory, *, min_bytes) -> Path | None`; `drill(db, directory, *, min_bytes) -> str` ("" ok); `verify(path, *, min_bytes) -> str` ("" ok); `BackupError`; `MIN_BYTES`
