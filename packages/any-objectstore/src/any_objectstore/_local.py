"""LocalStore: objects as files under a root directory, each with its sha256 in a ``<key>.sha256`` sidecar."""

from __future__ import annotations

import os
from pathlib import Path
from typing import IO, TYPE_CHECKING

from atomic_io import atomic_write_stream, atomic_write_text

from any_objectstore._base import ObjectInfo, ObjectMissingError, ObjectStore, check_key

if TYPE_CHECKING:
    from collections.abc import Iterator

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
        # A prefix is a string, not a directory: walk from the deepest directory it fully names, then filter by startswith.
        head = prefix.rpartition("/")[0]
        parts = head.split("/") if head else []
        if any(part in {"", ".", ".."} for part in parts):
            return  # no stored key has such a component, and `..` or `/` must not leave the root
        found: list[ObjectInfo] = []
        self._collect(self.root.joinpath(*parts), prefix, found)
        found.sort(key=lambda info: info.key)
        yield from found

    def _collect(self, directory: Path, prefix: str, found: list[ObjectInfo]) -> None:
        if not directory.is_dir():
            return
        for entry in sorted(os.scandir(directory), key=lambda e: e.name):
            if entry.is_dir(follow_symlinks=False):
                below = Path(entry.path).relative_to(self.root).as_posix() + "/"
                if below.startswith(prefix) or prefix.startswith(below):  # else no key under it can match
                    self._collect(Path(entry.path), prefix, found)
            elif entry.is_file() and not entry.name.endswith(_SIDECAR) and not entry.name.startswith("."):
                key = Path(entry.path).relative_to(self.root).as_posix()
                if key.startswith(prefix) and Path(entry.path + _SIDECAR).exists():
                    found.append(ObjectInfo(key, entry.stat().st_size))
