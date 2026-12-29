# Changelog

- 0.4.0: breaking (types only)  ⇒  `Stage.leaves()` `tuple[Stage[Any, Any], ...]` ⇒ `tuple[PipelineLeaf, ...]`; `Fn[I, O]` `Callable[[I], Coroutine[Any, Any, O]]` ⇒ `Callable[[I], Coroutine[None, None, O]]`

## 0.6.0

- ⇒ additive, source-compatible: `Fingerprint(stage, version, input, visit=1)` (visit = which attempt at the same stage/version/input; part of equality); `fingerprint(stage, version, value, visit=1)`; `Entry(run, fingerprint, value, at, state="done", seq=0)` with `state` `"intent" | "done"` and `seq` assigned by the journal on append (strictly increasing, excluded from equality, read-only for callers)
- + `begin(journal, run, fp, guard=)` appends an intent; `settle(journal, run, fp, value, guard=)` appends the result; `standing(entries, fp) -> Standing(state "absent"|"unknown"|"done", visit)` judges the highest visit of that work; `next_visit(entries, fp)`; `to_record(entry) -> dict` (JSON-ready, carries `seq`) for deriving a JSONL log
- `Journal` Protocol unchanged; `check_journal` now also checks `seq`, `visit`, `state`: an adapter that drops them fails it (the only adapter in shelf, sqlite-journal, is updated)
- no hash chain, no separate event stream; `Stage`/`run` do not write to a journal (the consumer drives `begin`/`settle`)

## 0.5.0

- + `Journal` Protocol (`append(entry, *, guard)`, `read(run) -> tuple[Entry, ...]`), `Entry(run, fingerprint, value, at)`, `Fingerprint(stage, version, input)`, `fingerprint(stage, version, value)`, `MemoryJournal`, `check_journal(make)` (contract for adapters); `guard` raises when the writer's turn passed and runs inside the adapter's write step; nothing else changed.

## 0.3.0

- `FileStore` hashes its key through `content_digest.digest_bytes(..., length=64)`: the same file names (golden-tested); new dependency `content-digest>=0.2,<1`

## 0.2.0

- New `FileStore(directory)`: a `Store[str]` (async `get(key) -> str | None`, `put(key, value)`), one file per key named `<readable prefix>-<sha256 of key>.txt`, written with `atomic_io.atomic_write_text`, directory created on first `put`. New dependency `atomic-io>=0.2,<1`.

## 0.1.0

- `Failed.cause` keeps the stage's own exception; `run_one` raises it; `Flow.otherwise(fallback)` turns a stage failure into a typed value (the record still shows it); two items with one key are refused; workers pull items instead of one task per item; `str(flow)` is its shape.
- Typed async stages, `>>`, `gather`, `Limit`, `run`, `Report`, `Persistent`, `blocking`.
