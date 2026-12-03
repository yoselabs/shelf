"""The ObjectStore contract: key rules, hashing and put-if-absent live here, once; a backend only moves bytes."""

from __future__ import annotations

import io
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import IO, TYPE_CHECKING, TypeAlias

from atomic_io import atomic_write_stream
from content_digest import digest_bytes, digest_file, digest_stream

if TYPE_CHECKING:
    from collections.abc import Iterator

Source: TypeAlias = bytes | Path | IO[bytes]
"""What ``put`` accepts: the bytes, a file path, or a seekable binary stream (read from its current position)."""

_CHUNK = 1024 * 1024


class ObjectStoreError(Exception):
    """Base of every error this package raises."""


class ObjectMissingError(ObjectStoreError):
    """The key holds no object."""


class HashMismatchError(ObjectStoreError):
    """Bytes do not hash to the sha256 expected of them (given by the caller, or recorded when the object was put)."""


class KeyExistsDifferentError(ObjectStoreError):
    """The key already holds an object with another sha256; objects are never replaced."""


@dataclass(frozen=True)
class ObjectInfo:
    """What a store knows about one object. ``sha256`` is None only in a listing, which does not read metadata."""

    key: str
    size: int
    sha256: str | None = None


@dataclass(frozen=True)
class Stored:
    """The result of ``put``: ``created`` is False when the very same object was already there."""

    key: str
    size: int
    sha256: str
    created: bool


def check_key(key: str) -> str:
    """Return ``key`` if it is a safe relative path of non-empty segments; raise ``ValueError`` otherwise."""
    parts = key.split("/")
    if (
        not key
        or key.startswith("/")
        or any(p in {"", ".", ".."} for p in parts)
        or "\\" in key
        or "\x00" in key
        or key.endswith(".sha256")
    ):
        msg = f"unsafe object key: {key!r}"
        raise ValueError(msg)
    return key


def _hash_stream(stream: IO[bytes]) -> tuple[str, int]:
    start = stream.tell()
    sha = digest_stream(stream, length=64)
    size = stream.tell() - start
    stream.seek(start)
    return sha, size


class ObjectStore(ABC):
    """An immutable-object store. Subclasses implement the four ``_`` primitives; callers use the public methods."""

    # --- what a backend provides -------------------------------------------------------------------------------
    @abstractmethod
    def backend_stat(self, key: str) -> ObjectInfo | None: ...

    @abstractmethod
    def backend_write(self, key: str, stream: IO[bytes], sha256: str) -> None: ...

    @abstractmethod
    def backend_open(self, key: str) -> IO[bytes]:
        """A readable binary stream of the object; ``ObjectMissingError`` when absent. The caller closes it."""

    @abstractmethod
    def backend_list(self, prefix: str) -> Iterator[ObjectInfo]: ...

    # --- the contract -------------------------------------------------------------------------------------------
    def put(self, key: str, source: Source, *, sha256: str | None = None) -> Stored:
        """Store ``source`` under ``key`` unless that very object is already there. Never replaces.

        Raises ``HashMismatchError`` when ``sha256`` is given and the bytes differ, ``KeyExistsDifferentError`` when the key
        holds another object.
        """
        check_key(key)
        match source:
            case bytes():
                actual, size = digest_bytes(source, length=64), len(source)
                stream: IO[bytes] = io.BytesIO(source)
                owned = True
            case Path():
                actual, size = digest_file(source, length=64), source.stat().st_size
                stream = source.open("rb")
                owned = True
            case _:
                actual, size = _hash_stream(source)
                stream, owned = source, False
        try:
            if sha256 is not None and sha256 != actual:
                msg = f"{key}: expected sha256 {sha256}, bytes hash to {actual}"
                raise HashMismatchError(msg)
            existing = self.backend_stat(key)
            if existing is not None:
                if existing.sha256 == actual:
                    return Stored(key, size, actual, created=False)
                msg = f"{key} already holds sha256 {existing.sha256}, not {actual}"
                raise KeyExistsDifferentError(msg)
            self.backend_write(key, stream, actual)
            return Stored(key, size, actual, created=True)
        finally:
            if owned:
                stream.close()

    def stat(self, key: str) -> ObjectInfo | None:
        """Size and recorded sha256 of ``key``, or None when absent."""
        return self.backend_stat(check_key(key))

    def exists(self, key: str) -> bool:
        return self.stat(key) is not None

    def list(self, prefix: str = "") -> Iterator[ObjectInfo]:
        """Objects whose key starts with ``prefix``, in key order; ``sha256`` is None (use ``stat`` for it)."""
        return self.backend_list(prefix)

    def read(self, key: str) -> bytes:
        """The object's bytes, checked against the recorded sha256; the whole object is in memory (``download`` for big ones)."""
        with self.backend_open(check_key(key)) as f:
            data = f.read()
        self._check(key, digest_bytes(data, length=64))
        return data

    def download(self, key: str, dest: Path) -> Path:
        """Stream the object to ``dest`` (written atomically), checked against the recorded sha256 before it replaces anything."""
        check_key(key)

        def check(tmp: Path) -> None:
            self._check(key, digest_file(tmp, length=64))

        with self.backend_open(key) as src:
            atomic_write_stream(dest, src, before_swap=check)
        return dest

    def verify(self, key: str) -> bool:
        """True when the stored bytes still hash to the recorded sha256; False when they do not; ``ObjectMissingError`` when absent."""
        check_key(key)
        with self.backend_open(key) as src:
            actual = digest_stream(src, length=64)
        info = self.backend_stat(key)
        return info is not None and info.sha256 == actual

    def _check(self, key: str, actual: str) -> None:
        info = self.backend_stat(key)
        if info is None:
            raise ObjectMissingError(key)
        if info.sha256 != actual:
            msg = f"{key}: recorded sha256 {info.sha256}, bytes hash to {actual}"
            raise HashMismatchError(msg)
