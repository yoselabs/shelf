from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel, ValidationError

from layered_config.extends import ExtendsRefused, _leaves, resolve

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from pydantic_core import ErrorDetails

_MISSING = "missing"


class Source(StrEnum):
    DEFAULT = "default"
    FILE = "file"
    FLAG = "flag"


@dataclass(frozen=True, slots=True)
class Refused[R: StrEnum]:
    reason: R
    key: str = ""
    detail: str = ""


@dataclass(frozen=True, slots=True)
class Loaded[M: BaseModel]:
    value: M
    sources: Mapping[str, Source] = field(default_factory=dict)
    origins: Mapping[str, Path] = field(default_factory=dict)

    def origin_of(self, key: str) -> Path | None:
        return self.origins.get(key)

    def source_of(self, key: str) -> Source:
        if key in self.sources:
            return self.sources[key]
        if key.split(".", 1)[0] in self.value.__class__.model_fields:
            return Source.DEFAULT
        raise KeyError(key)


def _nested(leaves: Mapping[str, object]) -> dict[str, object]:
    root: dict[str, object] = {}
    for path, value in leaves.items():
        *parents, last = path.split(".")
        node = root
        for name in parents:
            child = node.get(name)
            if not isinstance(child, dict):
                child = node[name] = dict[str, object]()
            node = child
        node[last] = value
    return root


@dataclass(frozen=True, slots=True)
class ConfigLayers[M: BaseModel, R: StrEnum]:
    model: type[M]
    toml: R
    default: R
    by_error: Mapping[str, R] = field(default_factory=dict)
    extends: R | None = None

    def load(self, text: str | None, flags: Mapping[str, object] | None = None, home: Path | None = None) -> Loaded[M] | Refused[R]:
        try:
            table = tomllib.loads(text or "")
        except tomllib.TOMLDecodeError as error:
            return Refused(self.toml, "", str(error))
        return self._layered(_leaves(table), {}, flags, home)

    def load_file(
        self, path: Path, flags: Mapping[str, object] | None = None, home: Path | None = None, read: Callable[[Path], str] = Path.read_text
    ) -> Loaded[M] | Refused[R]:
        found = resolve(path, read)
        if isinstance(found, ExtendsRefused):
            return Refused(self.toml if found.kind == "toml" else self.extends or self.default, "", found.detail)
        return self._layered(found.leaves, found.origins, flags, home)

    def _layered(
        self, from_file: dict[str, object], origins: Mapping[str, Path], flags: Mapping[str, object] | None, home: Path | None
    ) -> Loaded[M] | Refused[R]:
        context: dict[str, object] = {"home": home}
        given = {key: value for key, value in (flags or {}).items() if value is not None}
        alone = self._validated(from_file, context)
        errors = [item for item in alone if item["type"] != _MISSING] if isinstance(alone, list) else []
        merged = self._validated({**from_file, **given}, context)
        if isinstance(merged, list):
            errors += merged
        elif not errors:
            kept = {key: path for key, path in origins.items() if key not in given}
            return Loaded(merged, dict.fromkeys(from_file, Source.FILE) | dict.fromkeys(given, Source.FLAG), kept)
        first = errors[0]
        return Refused(self.by_error.get(first["type"], self.default), ".".join(str(part) for part in first["loc"]), first["msg"])

    def _validated(self, leaves: Mapping[str, object], context: dict[str, object]) -> M | list[ErrorDetails]:
        try:
            return self.model.model_validate(_nested(leaves), context=context)
        except ValidationError as error:
            return error.errors()
