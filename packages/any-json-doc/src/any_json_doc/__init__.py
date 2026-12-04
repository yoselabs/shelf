"""One JSON document per file, replaced atomically and read as one of four states.

``Doc.read()`` never guesses: a file that is there but unusable is ``Torn`` (half written, bad JSON, wrong shape, unreadable)
or ``ForeignVersion`` (another install's schema), never "empty". The caller decides; ``get`` is the lossy view for caches,
``need`` the strict one. The record type is the host's: it passes ``load`` (JSON value -> record) and ``dump`` (record -> JSON
value). ``load`` raises ``ValueError`` for a bad shape and :class:`ForeignVersionError` for a record of another version.
"""

from __future__ import annotations

import json
import os
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from atomic_io import atomic_write_bytes, atomic_write_json
from content_digest import digest_bytes
from process_lock import ProcessLock

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = [
    "Absent",
    "AnyJsonDocError",
    "ConflictError",
    "Doc",
    "DocSet",
    "ForeignVersion",
    "ForeignVersionError",
    "Present",
    "Read",
    "RefusedError",
    "Torn",
    "refusal",
]


class _Updates(threading.local):
    def __init__(self) -> None:
        self.paths: set[Path] = set()


_UPDATES = _Updates()


class AnyJsonDocError(ValueError):
    """Root of what any-json-doc refuses."""


class ConflictError(AnyJsonDocError):
    """An update's expected revision differs from the bytes currently at ``path``."""

    def __init__(self, path: Path, found: str, expected: str) -> None:
        super().__init__(f"{path}: revision {found!r}, expected {expected!r}")
        self.path = path
        self.found = found
        self.expected = expected


class RefusedError(AnyJsonDocError):
    """``need`` met a file that is there and cannot be read; the message names the file."""


class ForeignVersionError(AnyJsonDocError):
    """Raised by a host's ``load`` for a record whose version is not the one this install reads."""

    def __init__(self, found: object, want: int) -> None:
        super().__init__(f"version {found!r}, want {want}")
        self.found = found
        self.want = want


@dataclass(frozen=True)
class Present[T]:
    rec: T


@dataclass(frozen=True)
class Absent:
    """No file (nothing was ever written, or it was deleted)."""


@dataclass(frozen=True)
class Torn:
    """A file that is there and is not a record: half written, bad JSON, a wrong shape, or unreadable.

    ``why`` is the underlying error text for a human (it goes into the ``need`` message). Callers branch on the state
    (Torn vs ForeignVersion), never on ``why``: the causes are the stdlib's and the host's own, with no closed set to type.
    """

    path: Path
    why: str


@dataclass(frozen=True)
class ForeignVersion:
    """A record of another version (an older or newer install wrote it): never migrated, never read as empty."""

    path: Path
    found: object
    want: int


type Read[T] = Present[T] | Absent | Torn | ForeignVersion


def refusal(r: Torn | ForeignVersion) -> str:
    if isinstance(r, Torn):
        return f"{r.path} is torn or not a record of this version ({r.why}): fix or delete it; it is not read as empty"
    return f"{r.path} is v{r.found!r}, this install reads v{r.want}: delete it or run the install that wrote it"


def _same[T](value: T) -> T:
    return value


class Doc[T]:
    """One JSON document (indent 1), replaced atomically: a reader sees the old file or the new one, never half."""

    def __init__(
        self,
        path: Path,
        load: Callable[[Any], T] = _same,  # pyrefly: ignore[explicit-any]  # Any: boundary: the default `_same` makes T the caller's JSON shape
        dump: Callable[[T], object] = _same,
        *,
        fsync: bool = False,
    ) -> None:
        self.path = Path(path)
        self._load = load
        self._dump = dump
        self._fsync = fsync

    def read(self) -> Read[T]:
        return self.read_rev()[0]

    def read_rev(self) -> tuple[Read[T], str]:
        """Read once, returning the decoded state and SHA-256 of those bytes (absent: '').

        Revisions are opaque strings. Equal bytes = equal state, so an A->B->A change
        is not a conflict (intended). An unreadable file is Torn with revision ''.
        """
        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            return Absent(), ""
        except (OSError, ValueError) as err:
            return Torn(self.path, str(err)), ""
        return self._decode(raw), digest_bytes(raw, length=64)

    def _decode(self, raw: bytes) -> Read[T]:
        try:
            return Present(self._load(json.loads(raw.decode("utf-8"))))
        except ForeignVersionError as err:
            return ForeignVersion(self.path, err.found, err.want)
        except ValueError as err:  # bad UTF-8, JSON, or a host's shape refusal
            return Torn(self.path, str(err))

    def update(self, fn: Callable[[T | None], T], *, expect: str | None = None) -> T:
        """Lock, re-read, optionally compare revision, transform, and atomically write.

        Equal bytes = equal state: an A->B->A change is not a conflict (intended).
        Writers must use update to participate in locking; write/delete do not lock.
        Torn/ForeignVersion raise RefusedError; stale expect raises ConflictError; lock
        timeouts propagate LockHeldError. Recursive updates of this path raise RuntimeError.
        """
        key = self.path.resolve()
        if key in _UPDATES.paths:
            msg = f"recursive update of {self.path}"
            raise RuntimeError(msg)
        lock = ProcessLock.acquire_exclusive(Path(str(self.path) + ".lock"), timeout=10.0)
        _UPDATES.paths.add(key)
        try:
            current, revision = self.read_rev()
            if isinstance(current, (Torn, ForeignVersion)):
                raise RefusedError(refusal(current))
            if expect is not None and expect != revision:
                raise ConflictError(self.path, revision, expect)
            rec = fn(current.rec if isinstance(current, Present) else None)
            self.write(rec)
            return rec
        finally:
            _UPDATES.paths.remove(key)
            lock.release()

    def get(self) -> T | None:
        """The record, None for anything else (Absent, Torn, ForeignVersion): for files that can be derived again."""
        r = self.read()
        return r.rec if isinstance(r, Present) else None

    def need(self) -> T | None:
        """The record, None when there is no file; RefusedError (naming the file) when one is there and cannot be read."""
        r = self.read()
        if isinstance(r, (Torn, ForeignVersion)):
            raise RefusedError(refusal(r))
        return r.rec if isinstance(r, Present) else None

    def write(self, rec: T) -> None:
        atomic_write_json(self.path, self._dump(rec), indent=1, fsync=self._fsync)

    def seal(self, rec: T) -> None:
        """Publish ``rec`` as this document's final content, once: never replaced afterwards.

        The bytes are those ``write`` would store, flushed to disk (file and folder) and then linked into place, so a reader sees no
        file or the whole sealed one. Sealing the same bytes again is a no-op; different bytes (or any other file already at
        ``path``) raise :class:`ConflictError` and change nothing. ``write`` does not know about a seal: the host keeps the sealed and
        the live document at different paths, as the duration evidence of task-loop does.
        """
        data = _body(self._dump(rec))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.parent / f".{self.path.name}.{uuid.uuid4().hex}.seal"
        try:
            atomic_write_bytes(tmp, data)  # whole and on disk before it gets its name
            try:
                os.link(tmp, self.path)
            except FileExistsError:
                found = self.path.read_bytes()
                if found != data:
                    raise ConflictError(self.path, digest_bytes(found, length=64), digest_bytes(data, length=64)) from None
        finally:
            tmp.unlink(missing_ok=True)
        directory = os.open(self.path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)

    def delete(self) -> None:
        self.path.unlink(missing_ok=True)


def _body(value: object) -> bytes:
    """The bytes ``atomic_write_json(indent=1)`` stores: UTF-8 JSON, non-ASCII kept, one trailing newline."""
    return (json.dumps(value, indent=1, ensure_ascii=False) + "\n").encode("utf-8")


class DocSet[T]:
    """One :class:`Doc` per key, kept as ``folder / (key + suffix)``; ``keys()`` lists the folder.

    A flat folder with one suffix; a key is a file stem (no path separator). A layout that is not that is several
    ``Doc``s, not a ``DocSet``.
    """

    def __init__(
        self,
        folder: Path,
        suffix: str = ".json",
        load: Callable[[Any], T] = _same,  # pyrefly: ignore[explicit-any]  # Any: boundary: the default `_same` makes T the caller's JSON shape
        dump: Callable[[T], object] = _same,
        *,
        fsync: bool = False,
    ) -> None:
        if not suffix.startswith(".") or "/" in suffix:
            msg = f"suffix must be a dot extension such as '.json', got {suffix!r}"
            raise ValueError(msg)
        self._folder = Path(folder)
        self._suffix = suffix
        self._load = load
        self._dump = dump
        self._fsync = fsync

    def of(self, key: str) -> Doc[T]:
        if not key or "/" in key or key.startswith("."):
            msg = f"key must be a plain file stem, got {key!r}"
            raise ValueError(msg)
        return Doc(self._folder / (key + self._suffix), self._load, self._dump, fsync=self._fsync)

    def keys(self) -> list[str]:
        """Keys that have a file; dot-files (a writer's leftover temp) are not keys."""
        try:
            names = [p.name for p in self._folder.iterdir()]
        except OSError:
            return []
        return sorted(n[: -len(self._suffix)] for n in names if n.endswith(self._suffix) and not n.startswith("."))
