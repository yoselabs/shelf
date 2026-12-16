# Changelog

- 0.4.0: breaking (types only)  ⇒  `Stage.leaves()` `tuple[Stage[Any, Any], ...]` ⇒ `tuple[PipelineLeaf, ...]`; `Fn[I, O]` `Callable[[I], Coroutine[Any, Any, O]]` ⇒ `Callable[[I], Coroutine[None, None, O]]`

## 0.5.0

- + `Journal` Protocol (`append(entry, *, check)`, `read(run) -> tuple[Entry, ...]`), `Entry(run, fingerprint, value, at)`, `Fingerprint(stage, version, input)`, `fingerprint(stage, version, value)`, `MemoryJournal`, `check_journal(make)` (contract for adapters); `check` raises when the writer's turn passed and runs inside the adapter's write step; nothing else changed.

## 0.3.0

- `FileStore` hashes its key through `content_digest.digest_bytes(..., length=64)`: the same file names (golden-tested); new dependency `content-digest>=0.2,<1`

## 0.2.0

- New `FileStore(directory)`: a `Store[str]` (async `get(key) -> str | None`, `put(key, value)`), one file per key named `<readable prefix>-<sha256 of key>.txt`, written with `atomic_io.atomic_write_text`, directory created on first `put`. New dependency `atomic-io>=0.2,<1`.

## 0.1.0

- `Failed.cause` keeps the stage's own exception; `run_one` raises it; `Flow.otherwise(fallback)` turns a stage failure into a typed value (the record still shows it); two items with one key are refused; workers pull items instead of one task per item; `str(flow)` is its shape.
- Typed async stages, `>>`, `gather`, `Limit`, `run`, `Report`, `Persistent`, `blocking`.
