from __future__ import annotations

from typing import TYPE_CHECKING, Self

from content_digest import digest_bytes

from any_document_store.document_store import DocumentStore, NoMemo, Put, Read
from any_document_store.store_changes import pending_changes, put_digests, record_id, validate_changes

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Mapping, MutableMapping, Sequence
    from types import TracebackType

    from any_document_store.document_store import Delete, Format, Stored


class MemoryStore:
    def __init__(self, codec: Format, *, create_only: Callable[[str], bool]) -> None:
        self.format, self.create_only = codec, create_only
        self.contents: MutableMapping[str, bytes] = {}

    def get(self, ids: Collection[str] | None = None) -> Mapping[str, Stored]:
        selected = self.contents if ids is None else {name: self.contents[name] for name in map(record_id, ids) if name in self.contents}
        files = {name + self.format.suffix: data for name, data in selected.items()}
        return {
            name.removesuffix(self.format.suffix): stored
            for name, stored in DocumentStore(Read(files), self.format, NoMemo(), verify=False).read().documents.items()
        }

    def save(
        self, changes: Sequence[Put | Delete], *, seen: Mapping[str, str | None], accept: Callable[[], None] | None = None
    ) -> Mapping[str, str]:
        validate_changes(changes, seen)
        current = {name: digest_bytes(self.contents[name], length=64) for name in seen if name in self.contents}
        pending = pending_changes(changes, current, seen, self.create_only, self.format)
        candidate = {change.id: self.format.encode(change.id, change.document) if isinstance(change, Put) else None for change in pending}
        current.update({name: digest_bytes(data, length=64) for name, data in candidate.items() if data is not None})
        result = put_digests(changes, current)
        with MemorySave(self, candidate):
            if accept is not None:
                accept()
        return result


class MemorySave:
    def __init__(self, store: MemoryStore, candidate: dict[str, bytes | None]) -> None:
        self.store, self.candidate = store, candidate
        self.before = {name: store.contents.get(name) for name in candidate}

    def __enter__(self) -> Self:
        self.apply(self.candidate)
        return self

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None, traceback: TracebackType | None) -> bool:
        if error is not None:
            self.apply(self.before)
        return False

    def apply(self, changes: dict[str, bytes | None]) -> None:
        for name, data in changes.items():
            if data is None:
                self.store.contents.pop(name, None)
            else:
                self.store.contents[name] = data
