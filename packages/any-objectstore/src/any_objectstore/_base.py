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

_CHUNK = 1024 * 1024


class ObjectStoreError(Exception):
    pass


class ObjectMissingError(ObjectStoreError):
    pass


class HashMismatchError(ObjectStoreError):
    pass


class KeyExistsDifferentError(ObjectStoreError):
    pass


@dataclass(frozen=True)
class ObjectInfo:
    key: str
    size: int
    sha256: str | None = None


@dataclass(frozen=True)
class Stored:
    key: str
    size: int
    sha256: str
    created: bool


def check_key(key: str) -> str:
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
    @abstractmethod
    def backend_stat(self, key: str) -> ObjectInfo | None: ...

    @abstractmethod
    def backend_write(self, key: str, stream: IO[bytes], sha256: str) -> None: ...

    @abstractmethod
    def backend_open(self, key: str) -> IO[bytes]:
        pass

    @abstractmethod
    def backend_list(self, prefix: str) -> Iterator[ObjectInfo]: ...

    def put(self, key: str, source: Source, *, sha256: str | None = None) -> Stored:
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
        return self.backend_stat(check_key(key))

    def exists(self, key: str) -> bool:
        return self.stat(key) is not None

    def list(self, prefix: str = "") -> Iterator[ObjectInfo]:
        return self.backend_list(prefix)

    def read(self, key: str) -> bytes:
        with self.backend_open(check_key(key)) as f:
            data = f.read()
        self._check(key, digest_bytes(data, length=64))
        return data

    def download(self, key: str, dest: Path) -> Path:
        check_key(key)

        def check(tmp: Path) -> None:
            self._check(key, digest_file(tmp, length=64))

        with self.backend_open(key) as src:
            atomic_write_stream(dest, src, before_swap=check)
        return dest

    def verify(self, key: str) -> bool:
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
