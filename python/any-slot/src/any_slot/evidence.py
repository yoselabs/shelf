from __future__ import annotations

import json
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["Evidence"]

type Facts = dict[str, str | float | bool]


class Evidence:
    def __init__(self, root: Path) -> None:
        self._root = root

    def read(self, name: str) -> Facts:
        try:
            data: object = json.loads(self._file(name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict):
            return {}
        found = cast("dict[str, object]", data)
        return {key: value for key, value in found.items() if isinstance(value, str | float | bool)}

    def update(self, name: str, **facts: str | float | bool) -> None:
        merged = {**self.read(name), **facts}
        self._root.mkdir(parents=True, exist_ok=True)
        target = self._file(name)
        scratch = target.with_name(f"{target.name}.tmp")
        scratch.write_text(json.dumps(merged), encoding="utf-8")
        scratch.replace(target)

    def clear(self, name: str) -> None:
        self._file(name).unlink(missing_ok=True)

    def _file(self, name: str) -> Path:
        return self._root / f"{name}.evidence"
