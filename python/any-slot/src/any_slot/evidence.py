from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import TypeAdapter, ValidationError

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["Evidence"]

type Facts = dict[str, str | float | bool]

_FACTS: TypeAdapter[Facts] = TypeAdapter(Facts)


class Evidence:
    def __init__(self, root: Path) -> None:
        self._root = root

    def read(self, name: str) -> Facts:
        try:
            return _FACTS.validate_json(self._file(name).read_bytes())
        except (OSError, ValidationError):
            return {}

    def update(self, name: str, **facts: str | float | bool) -> None:
        merged = {**self.read(name), **facts}
        self._root.mkdir(parents=True, exist_ok=True)
        target = self._file(name)
        scratch = target.with_name(f"{target.name}.tmp")
        scratch.write_bytes(_FACTS.dump_json(merged))
        scratch.replace(target)

    def clear(self, name: str) -> None:
        self._file(name).unlink(missing_ok=True)

    def _file(self, name: str) -> Path:
        return self._root / f"{name}.evidence"
