# any-document-store

Decoded document views and transactional record stores with optimistic concurrency and recoverable file publication.

Default view: `View` holds a content identity and `Stored` documents; `Store.get()` maps suffixless record IDs to `Stored` values.

Opt-ins: memo verification, application locking, custom file sources, publication hooks and immutable-record retention.

```python
from contextlib import nullcontext
from pathlib import Path

from any_document_store import Document, FileSettings, FilesStore, Put

store = FilesStore(
    Path("records"),
    FileSettings(
        format=codec,
        journal=Path("records.undo"),
        envelope="records-undo",
        guard=nullcontext,
        create_only=lambda name: name.startswith("history/"),
        retain=lambda path: False,
        prefix=".owned-",
    ),
)
saved = store.save([Put("notes/first", Document({"text": "Hello"}))], seen={"notes/first": None})
assert store.get({"notes/first"})["notes/first"].digest == saved["notes/first"]
```

The caller supplies a `Format` with `name`, `suffix`, `stamp`, `decode(bytes) -> Document` and
`encode(name, document) -> bytes`. `MemoryStore(codec, create_only=...)` offers the same `Store` port.
Record IDs omit the suffix. Reads return fresh decoded values and content digests. `seen` contains every changed or relied-on
ID and its last digest (`None` for an absent record). A stale transaction raises `StaleError` before writing; an exact repeat
preserves the files and still runs the acceptance callback. The callback sees the complete candidate; its failure rolls back
the batch. Create-only records allow identical repeats and refuse replacement or deletion with `CreateOnlyError`.

`DocumentStore(source, codec, memo, verify=False).read(at=None)` returns a `View` with a stable content identity and
`Stored` documents. `Unreadable` keeps the original bytes and decoding error. `Read` wraps bytes already read; `NoMemo`
disables caching. Pass `verify=True` to compare memo hits with fresh decodes and raise `MemoMismatchError` on disagreement.
The keyword is required so each caller explicitly chooses verification.

`any_document_store.document_store.encode_memo()` and `decode_memo()` retain conversion failures as
`MemoRejected(error)` outcomes. `remembered()` and `recalled()` explicitly handle these rejections as `None`: memoization is
optional, and a rejected cache entry is decoded from its source bytes again. Unexpected exceptions still propagate.

File settings keep application rules outside the store: the guard owns locking, `files` can supply a custom read source,
`validate` adds path checks, `directories` declares needed folders, and `prepare` returns a commit callback. Transactions run
prepare, writes, accept, cleanup, commit. `retain` and `retention_order` decide which immutable publications survive rollback.
Use a journal outside the record tree; choose a private prefix and an application-specific envelope. Recovery restores exact
before-image bytes and modes, removes only owned immutable links, and preserves independent edits with notices. Call
`recover_publication(directory, settings)` under the same guard before serving reads after a crash; saves recover first.
This assumes exclusive access through the supplied guard; the package does not provide interprocess locking.
Named package exceptions derive from `DocumentStoreError` and retain their specific `ValueError` or `RuntimeError` families.

Journal pieces (`UndoImage`, `UndoRecord`, `encode`, `decode`, `retain_undo`, `forget_undo`) and file inspection/recovery
helpers are public for adapters that coordinate a larger publication. The envelope and `invalid_journal` wording are caller
settings; the encoded version is 1. `ReloadRefusedError` reports unsafe paths, invalid journals and unresolved recovery.
`listing()` returns paths in sorted order and `None` for an absent directory.

Install `any-document-store[testing]` to certify another adapter with the same scenarios:

```python
from any_document_store.testing import StoreContract

class TestMyStore(StoreContract):
    pass
```

Supply one pytest fixture, `store_factory`, returning a zero-argument factory for a fresh empty `Store`. Configure its
create-only predicate for IDs beginning with `history/`; its codec must round-trip the `Document` values in the contract.
The scenarios exercise selection, staleness, dependency-only reads, repeats, acceptance rollback, create-only rules and
isolation from mutable caller values. Pytest is imported only by this optional testing module.
