from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Self

from atomic_io import atomic_replace_bytes
from content_digest import digest_bytes

from any_document_store.file_journal import ReloadRefusedError, UndoImage, UndoRecord, forget_undo, retain_undo
from any_document_store.publication_recovery import ImmutableFiles, before_image, inspect_path, rollback, validate_destinations

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from types import TracebackType

    from any_document_store.store_settings import FileSettings


@dataclass
class Publication:
    changes: Mapping[Path, bytes]
    removed: set[Path]
    created: ImmutableFiles
    accept: Callable[[], None] | None
    commit: Callable[[], None] | None
    undo: Callable[[BaseException], None]

    def __enter__(self) -> Self:
        return self

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None, traceback: TracebackType | None) -> bool:
        if error is not None:
            self.undo(error)
        return False

    def apply(self, base: Path, settings: FileSettings) -> None:
        self.created.prepare()
        self.created.persist()
        for directory in sorted(base / name for name in settings.directories):
            directory.mkdir(parents=True, exist_ok=True)
        for path, data in self.changes.items():
            validate_destinations(base, {path}, settings)
            if path in self.created.planned:
                self.created.create(path, data)
            else:
                atomic_replace_bytes(path, data)
        for path in sorted(self.removed):
            validate_destinations(base, {path}, settings)
            path.unlink()
        if self.accept is not None:
            self.accept()
        validate_destinations(base, {Path(temporary.name) for temporary in self.created.temporaries}, settings)
        self.created.cleanup()
        if self.commit is not None:
            self.commit()


def publish(
    base: Path, changes: Mapping[Path, bytes], removed: set[Path], accept: Callable[[], None] | None, settings: FileSettings
) -> None:
    paths = set(changes) | removed
    validate_destinations(base, paths | {base}, settings)
    immutable = {path for path in changes if settings.create_only(path.relative_to(base).as_posix().removesuffix(settings.format.suffix))}
    if any(inspect_path(path) is not None for path in immutable):
        message = "publication is create-only; an immutable destination already exists"
        raise ReloadRefusedError(message)
    before = {path: before_image(path, required=path in removed) for path in sorted(paths - immutable)}
    mutable = {
        path: UndoImage(before[path], digest_bytes(changes[path], length=64) if path in changes else None)
        for path in sorted(paths - immutable)
    }
    parents = {parent for path in paths for parent in path.parents} | {base}
    directories = {base / name for name in settings.directories}
    missing = {parent for parent in parents | directories if parent.is_relative_to(base) and inspect_path(parent) is None}
    commit = settings.prepare(sorted(paths)) if settings.prepare is not None else None
    created = ImmutableFiles(immutable, settings.prefix)
    created.persist = lambda: retain_undo(
        settings.journal,
        UndoRecord(mutable, missing, created.planned, created.witnesses, set(created.directories.values())),
        settings.envelope,
    )

    def undo(error: BaseException) -> None:
        record = UndoRecord(dict(mutable), missing, created.planned, created.witnesses, set(created.directories.values()))
        notices = rollback(base, record, error, created, settings=settings)
        if notices:
            raise ReloadRefusedError(str(error) + "\n" + "\n".join(notices)) from error

    publication = Publication(changes, removed, created, accept, commit, undo)
    with publication:
        publication.apply(base, settings)
    forget_undo(settings.journal)
