from __future__ import annotations

from typing import TYPE_CHECKING

from content_digest import digest_bytes

from any_document_store.document_store import DocumentStore, NoMemo, Put, Read
from any_document_store.publication import publish
from any_document_store.publication_recovery import inspect_path, read_bytes, recover_publication, validate_destinations
from any_document_store.store_changes import pending_changes, put_digests, record_id, validate_changes

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Mapping, Sequence
    from pathlib import Path

    from any_document_store.document_store import Delete, Stored
    from any_document_store.store_settings import FileSettings


class FilesStore:
    def __init__(self, directory: Path, settings: FileSettings) -> None:
        self.directory, self.settings = directory.absolute(), settings

    def get(self, ids: Collection[str] | None = None) -> Mapping[str, Stored]:
        settings, base = self.settings, self.directory
        if settings.files is not None:
            files = settings.files()
            if ids is not None:
                selected = {record_id(name) + settings.format.suffix for name in ids}
                files = {name: data for name, data in files.items() if name in selected}
        else:
            paths = (
                sorted(
                    path
                    for path in base.rglob("*" + settings.format.suffix)
                    if not any(part.startswith(settings.prefix) for part in path.relative_to(base).parts)
                )
                if ids is None
                else [base / (record_id(name) + settings.format.suffix) for name in ids]
            )
            validate_destinations(base, set(paths), settings)
            files = {path.relative_to(base).as_posix(): read_bytes(path) for path in paths if inspect_path(path) is not None}
        return {
            name.removesuffix(settings.format.suffix): stored
            for name, stored in DocumentStore(Read(files), settings.format, NoMemo(), verify=False).read().documents.items()
        }

    def save(
        self, changes: Sequence[Put | Delete], *, seen: Mapping[str, str | None], accept: Callable[[], None] | None = None
    ) -> Mapping[str, str]:
        validate_changes(changes, seen)
        with self.settings.guard():
            recover_publication(self.directory, self.settings)
            paths = {name: self.directory / (name + self.settings.format.suffix) for name in seen}
            validate_destinations(self.directory, set(paths.values()), self.settings)
            current = {name: digest_bytes(read_bytes(path), length=64) for name, path in paths.items() if inspect_path(path) is not None}
            pending = pending_changes(changes, current, seen, self.settings.create_only, self.settings.format)
            puts: dict[Path, bytes] = {}
            deletes: set[Path] = set()
            for change in pending:
                path = self.directory / (change.id + self.settings.format.suffix)
                if isinstance(change, Put):
                    puts[path] = self.settings.format.encode(change.id, change.document)
                else:
                    deletes.add(path)
            current.update(
                {
                    path.relative_to(self.directory).as_posix().removesuffix(self.settings.format.suffix): digest_bytes(data, length=64)
                    for path, data in puts.items()
                }
            )
            result = put_digests(changes, current)
            publish(self.directory, puts, deletes, accept, self.settings)
            return result
