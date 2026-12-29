from __future__ import annotations

import hashlib
import io
from typing import TYPE_CHECKING

from any_file import path_key
from atomic_io import atomic_write_text
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["TrustStore", "TrustStoreError", "folder_hash"]


def _yaml() -> YAML:
    return YAML(typ="safe")


class TrustStoreError(Exception):
    def __init__(self, path: Path, reason: str) -> None:
        super().__init__(f"trust store {path} is unusable: {reason}")
        self.path = path


def folder_hash(folder: Path, pattern: str = "*") -> str:
    h = hashlib.sha256()
    if folder.exists():
        for path in sorted(folder.glob(pattern), key=lambda p: p.name):
            if not path.is_file():
                continue
            h.update(path.name.encode("utf-8"))
            h.update(b"\0")
            h.update(path.read_bytes())
            h.update(b"\0")
    return h.hexdigest()


class TrustStore:
    def __init__(self, path: Path) -> None:
        self._path = path

    @property
    def path(self) -> Path:
        return self._path

    def grant(self, key: Path, folder: Path, *, pattern: str = "*") -> None:
        data = self._load()
        data[path_key(key)] = folder_hash(folder, pattern)
        self._save(data)

    def revoke(self, key: Path) -> bool:
        data = self._load()
        removed = data.pop(path_key(key), None)
        self._save(data)
        return removed is not None

    def is_trusted(self, key: Path, folder: Path, *, pattern: str = "*") -> bool:
        recorded = self._load().get(path_key(key))
        return recorded is not None and recorded == folder_hash(folder, pattern)

    def _load(self) -> dict[str, str]:
        if not self._path.exists():
            return {}
        try:
            data = _yaml().load(self._path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, YAMLError) as exc:
            raise TrustStoreError(self._path, str(exc)) from exc
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}

    def _save(self, data: dict[str, str]) -> None:
        buf = io.StringIO()
        _yaml().dump(data, buf)
        try:
            atomic_write_text(self._path, buf.getvalue())
        except OSError as exc:
            raise TrustStoreError(self._path, str(exc)) from exc
