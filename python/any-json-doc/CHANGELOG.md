# any-json-doc — changelog

- 0.4.0: + `Doc.seal(rec) -> None` (write-once: via atomic-io `write_once_bytes`; requires `atomic-io>=0.5,<1`; same bytes again is a no-op, other bytes or file raise `ConflictError`); existing behaviour unchanged.

- 0.3.1: calls `ProcessLock.acquire_exclusive` (process-lock 0.4.0); requires `process-lock>=0.4,<1`; no behaviour change

- 0.3.0: depends on `content-digest>=0.2,<1`; `read_rev` revision is `digest_bytes(raw, length=64)`, the same sha256 hex as before (no stored revision changes)

- 0.2.0: `Doc.read_rev() -> tuple[Read[T], str]`; `Doc.update(fn, *, expect=None) -> T` with process/thread locking and optimistic revisions; `ConflictError(path, found, expected)`; depends on `process-lock>=0.2,<1`.
