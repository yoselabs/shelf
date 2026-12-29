from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from atomic_io import WriteOnceConflictError, atomic_write_json, write_once_bytes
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
    pass


class ConflictError(AnyJsonDocError):
    def __init__(self, path: Path, found: str, expected: str) -> None:
        super().__init__(f"{path}: revision {found!r}, expected {expected!r}")
        self.path = path
        self.found = found
        self.expected = expected


class RefusedError(AnyJsonDocError):
    pass


class ForeignVersionError(AnyJsonDocError):
    def __init__(self, found: object, want: int) -> None:
        super().__init__(f"version {found!r}, want {want}")
        self.found = found
        self.want = want


@dataclass(frozen=True)
class Present[T]:
    rec: T


@dataclass(frozen=True)
class Absent:
    pass


@dataclass(frozen=True)
class Torn:
    path: Path
    why: str


@dataclass(frozen=True)
class ForeignVersion:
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
    def __init__(
        self,
        path: Path,
        load: Callable[[Any], T] = _same,  # pyrefly: ignore[explicit-any]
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
        except ValueError as err:
            return Torn(self.path, str(err))

    def update(self, fn: Callable[[T | None], T], *, expect: str | None = None) -> T:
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
        r = self.read()
        return r.rec if isinstance(r, Present) else None

    def need(self) -> T | None:
        r = self.read()
        if isinstance(r, (Torn, ForeignVersion)):
            raise RefusedError(refusal(r))
        return r.rec if isinstance(r, Present) else None

    def write(self, rec: T) -> None:
        atomic_write_json(self.path, self._dump(rec), indent=1, fsync=self._fsync)

    def seal(self, rec: T) -> None:
        data = _body(self._dump(rec))
        try:
            _ = write_once_bytes(self.path, data)
        except WriteOnceConflictError:
            found = self.path.read_bytes()
            raise ConflictError(self.path, digest_bytes(found, length=64), digest_bytes(data, length=64)) from None

    def delete(self) -> None:
        self.path.unlink(missing_ok=True)


def _body(value: object) -> bytes:
    return (json.dumps(value, indent=1, ensure_ascii=False) + "\n").encode("utf-8")


class DocSet[T]:
    def __init__(
        self,
        folder: Path,
        suffix: str = ".json",
        load: Callable[[Any], T] = _same,  # pyrefly: ignore[explicit-any]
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
        try:
            names = [p.name for p in self._folder.iterdir()]
        except OSError:
            return []
        return sorted(n[: -len(self._suffix)] for n in names if n.endswith(self._suffix) and not n.startswith("."))
