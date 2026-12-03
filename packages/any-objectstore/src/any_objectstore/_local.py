"""LocalStore: objects as files under a root directory, each with its sha256 in a ``<key>.sha256`` sidecar."""

from __future__ import annotations

from typing import IO, TYPE_CHECKING

from atomic_io import atomic_write_stream, atomic_write_text

from any_objectstore._base import ObjectInfo, ObjectMissingError, ObjectStore, check_key

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

_SIDECAR = ".sha256"


class LocalStore(ObjectStore):
    """A directory as an object store. The data file is moved into place before its sidecar, so an object whose
    sidecar is missing was never fully put: it reads as absent and a later ``put`` finishes it."""

    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        return self.root / check_key(key)

    def backend_stat(self, key: str) -> ObjectInfo | None:
        path = self._path(key)
        sidecar = path.with_name(path.name + _SIDECAR)
        try:
            return ObjectInfo(key, path.stat().st_size, sidecar.read_text(encoding="ascii").strip())
        except FileNotFoundError:
            return None

    def backend_write(self, key: str, stream: IO[bytes], sha256: str) -> None:
        path = self._path(key)
        atomic_write_stream(path, stream)
        atomic_write_text(path.with_name(path.name + _SIDECAR), sha256)

    def backend_open(self, key: str) -> IO[bytes]:
        try:
            return self._path(key).open("rb")
        except FileNotFoundError:
            raise ObjectMissingError(key) from None

    def backend_list(self, prefix: str) -> Iterator[ObjectInfo]:
        for path in sorted(self.root.rglob("*")):
            if not path.is_file() or path.name.endswith(_SIDECAR) or path.name.startswith("."):
                continue
            key = path.relative_to(self.root).as_posix()
            if key.startswith(prefix) and path.with_name(path.name + _SIDECAR).exists():
                yield ObjectInfo(key, path.stat().st_size)
