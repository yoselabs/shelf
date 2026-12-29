from __future__ import annotations

import errno
import stat
import tempfile
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from shutil import rmtree
from typing import TYPE_CHECKING, Self

from atomic_io import atomic_write_stream, fsync_directory, write_new_bytes
from content_digest import digest_bytes

from any_document_store.file_journal import ReloadRefusedError, UndoImage, UndoRecord, decode, forget_undo, retain_undo
from any_document_store.file_paths import InspectionError
from any_document_store.file_paths import inspect_link as inspect_storage_link
from any_document_store.file_paths import inspect_path as inspect_storage_path
from any_document_store.file_paths import validate_destinations as validate_paths

if TYPE_CHECKING:
    from collections.abc import Callable
    from os import stat_result
    from types import TracebackType

    from any_document_store.store_settings import FileSettings


@dataclass(kw_only=True)
class TemporaryDirectories:
    label: str = "private witness"
    temporaries: list[tempfile.TemporaryDirectory[str]] = field(default_factory=list)
    cleanup_attempts: dict[str, tuple[int, BaseException | None]] = field(default_factory=dict)

    def cleanup_directory(self, temporary: tempfile.TemporaryDirectory[str], limit: int) -> BaseException | None:
        count, failure = self.cleanup_attempts.get(temporary.name, (0, None))
        while True:
            with Attempt() as inspection:
                if inspect_link(Path(temporary.name)) is None:
                    self.temporaries.remove(temporary)
                    failure = None
                    break
            if inspection.failure is not None:
                failure = inspection.failure
                count += 1
                if count >= limit:
                    break
                continue
            if count >= limit:
                break
            count += 1
            with Attempt() as cleanup:
                temporary.cleanup()
            if cleanup.failure is not None:
                failure = cleanup.failure
                if count >= limit:
                    break
            else:
                self.temporaries.remove(temporary)
                failure = None
                break
        if failure is not None:
            failure.add_note(f"{self.label} cleanup failed: {temporary.name}")
            self.cleanup_attempts[temporary.name] = (count, failure)
        else:
            self.cleanup_attempts.pop(temporary.name, None)
        return failure

    def cleanup(self, *, limit: int = 1) -> None:
        errors = []
        for temporary in tuple(self.temporaries):
            failure = self.cleanup_directory(temporary, limit)
            if failure is not None:
                errors.append(failure)
        if len(errors) == 1:
            raise errors[0]
        if errors:
            message = f"could not remove {self.label} directories"
            raise BaseExceptionGroup(message, errors)


@dataclass
class ImmutableFiles(TemporaryDirectories):
    planned: set[Path]
    prefix: str
    witnesses: dict[Path, tuple[int, int]] = field(default_factory=dict)
    directories: dict[Path, Path] = field(default_factory=dict)
    persist: Callable[[], None] = field(default=lambda: None)

    def prepare(self) -> None:
        for parent in sorted({path.parent for path in self.planned}):
            parent.mkdir(parents=True, exist_ok=True)
            temporary = tempfile.TemporaryDirectory(prefix=self.prefix, dir=parent, delete=False)
            self.temporaries.append(temporary)
            self.directories[parent] = Path(temporary.name)

    def create(self, path: Path, data: bytes) -> None:
        witness = self.directories[path.parent] / f"{len(self.witnesses)}.tmp"
        write_new_bytes(witness, data)
        prepared = inspect_path(witness)
        if prepared is None:
            message = f"private witness disappeared before publication: {witness}"
            raise ReloadRefusedError(message)
        self.witnesses[path] = (prepared.st_dev, prepared.st_ino)
        self.persist()
        path.hardlink_to(witness)
        fsync_directory(path.parent)

    def remove_owned(self, path: Path, expected: tuple[int, int]) -> None:
        actual = inspect_link(path)
        if actual is None:
            return
        if (actual.st_dev, actual.st_ino) == expected:
            path.unlink()

    def preserves(self, directory: Path) -> bool:
        return any(path.is_relative_to(directory) and inspect_link(path) is not None for path in self.planned)


def inspect_path(path: Path) -> stat_result | None:
    try:
        return inspect_storage_path(path)
    except ValueError as error:
        message = f"publication inspection failed for {path}: {error}"
        raise ReloadRefusedError(message) from error


def inspect_link(path: Path) -> stat_result | None:
    try:
        return inspect_storage_link(path)
    except ValueError as error:
        message = f"publication inspection failed for {path}: {error}"
        raise ReloadRefusedError(message) from error


def listing(directory: Path) -> tuple[Path, ...] | None:
    try:
        return tuple(sorted(directory.iterdir()))
    except FileNotFoundError:
        return None
    except OSError as error:
        message = f"publication directory unavailable for {directory}: {error}"
        raise ReloadRefusedError(message) from error


def read_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as error:
        message = f"publication content unavailable for {path}: {error}"
        raise ReloadRefusedError(message) from error


def before_image(path: Path, *, required: bool) -> tuple[bytes, int] | None:
    inspected = inspect_path(path)
    if inspected is None:
        if required:
            message = f"known publication target has no inspectable before-image: {path}"
            raise ReloadRefusedError(message)
        return None
    return read_bytes(path), stat.S_IMODE(inspected.st_mode)


def validate_destinations(base: Path, paths: set[Path], settings: FileSettings) -> None:
    try:
        validate_paths(base, paths)
        if settings.validate is not None:
            settings.validate(paths)
    except ValueError as error:
        raise ReloadRefusedError(str(error)) from error


def restore_path(path: Path, image: UndoImage) -> bool:
    live = before_image(path, required=False)
    content = None if live is None else live[0]
    before = None if image.before is None else image.before[0]
    if content == before:
        return False
    after = None if content is None else digest_bytes(content, length=64)
    if after != image.after:
        return True
    if image.before is None:
        path.unlink()
        fsync_directory(path.parent)
    else:
        data, mode = image.before
        atomic_write_stream(path, BytesIO(data), before_swap=lambda temporary: temporary.chmod(mode))
    return False


def remove_empty_directory(directory: Path) -> None:
    try:
        directory.rmdir()
    except OSError as failure:
        if failure.errno not in {errno.ENOTEMPTY, errno.EEXIST}:
            raise


def rollback(root: Path, record: UndoRecord, error: BaseException, immutable: ImmutableFiles, *, settings: FileSettings) -> tuple[str, ...]:
    errors: list[BaseException] = []
    kept: list[str] = []
    for path, image in sorted(record.mutable.items()):
        preserved = False
        with Attempt() as restoration:
            validate_destinations(root, {path}, settings)
            preserved = restore_path(path, image)
        if restoration.failure is not None:
            restoration.failure.add_note(f"publication recovery unresolved: {path}")
            errors.append(restoration.failure)
            continue
        kept.extend([f"Recovery kept independent value: {path}"] if preserved else [])
        del record.mutable[path]
        retain_undo(settings.journal, record, settings.envelope)
    errors.extend(clean_immutable(root, immutable, settings))
    errors.extend(clean_missing(root, record.missing, immutable, settings))
    if errors:
        message = "publication failed and rollback is unresolved: " + "; ".join(
            str(failure) + " " + " ".join(getattr(failure, "__notes__", ())) for failure in errors
        )
        raise BaseExceptionGroup(message + "\n" + "\n".join(kept), [error, *errors]) from error
    if inspect_path(settings.journal) is not None:
        forget_undo(settings.journal)
    return tuple(kept)


def clean_immutable(root: Path, immutable: ImmutableFiles, settings: FileSettings) -> list[BaseException]:
    errors: list[BaseException] = []
    for path, witness in sorted(immutable.witnesses.items(), key=lambda item: settings.retention_order(item[0])):
        with Attempt() as removal:
            validate_destinations(root, {path}, settings)
            if not settings.retain(path):
                immutable.remove_owned(path, witness)
        if removal.failure is not None:
            errors.append(removal.failure)
    with Attempt() as cleanup:
        validate_destinations(root, {Path(temporary.name) for temporary in immutable.temporaries}, settings)
        immutable.cleanup(limit=2)
    if cleanup.failure is not None:
        errors.append(cleanup.failure)
    return errors


def clean_missing(root: Path, missing: set[Path], immutable: ImmutableFiles, settings: FileSettings) -> list[BaseException]:
    errors: list[BaseException] = []
    for directory in sorted(missing, key=lambda path: (len(path.parts), str(path)), reverse=True):
        with Attempt() as removal:
            validate_destinations(root, {directory}, settings)
            inspected = inspect_path(directory)
            if inspected is not None and stat.S_ISDIR(inspected.st_mode) and not immutable.preserves(directory):
                remove_empty_directory(directory)
        if removal.failure is not None:
            errors.append(removal.failure)
    return errors


@dataclass
class Attempt:
    failure: BaseException | None = None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None, traceback: TracebackType | None) -> bool:
        self.failure = error
        return error is not None


def recover_publication(root: Path, settings: FileSettings) -> tuple[str, ...]:
    try:
        return recover_pending(root, settings)
    except BaseExceptionGroup as error:
        raise ReloadRefusedError(str(error)) from error
    except (OSError, InspectionError) as error:
        message = f"publication recovery unavailable for {root}: {error}"
        raise ReloadRefusedError(message) from error


def recover_pending(root: Path, settings: FileSettings) -> tuple[str, ...]:
    journal = settings.journal
    if inspect_path(journal) is None:
        return ()
    record = decode(read_bytes(journal), journal, settings.envelope, parse=settings.format.decode, invalid_journal=settings.invalid_journal)
    validate_destinations(root, record.paths(), settings)
    created = ImmutableFiles(record.planned, settings.prefix, witnesses=record.witnesses)
    for name in sorted(record.directories):
        if inspect_path(name) is not None:
            rmtree(name)
    created.directories = {name: name for name in record.directories}
    return rollback(root, record, ReloadRefusedError("interrupted publication"), created, settings=settings)
