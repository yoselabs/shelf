"""One config model, three layers (default, file, flag), the source of every key, and the first error as a closed reason."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from enum import StrEnum

from typing import TYPE_CHECKING

from pydantic import BaseModel, ValidationError

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from pydantic_core import ErrorDetails

_MISSING = "missing"


class Source(StrEnum):
    """Which layer set a key; the later layer wins."""

    DEFAULT = "default"
    FILE = "file"
    FLAG = "flag"


@dataclass(frozen=True, slots=True)
class Refused[R: StrEnum]:
    """The first refusal: the caller's reason, the dotted key it concerns ("" for the text as a whole) and pydantic's message."""

    reason: R
    key: str = ""
    detail: str = ""


@dataclass(frozen=True, slots=True)
class Loaded[M: BaseModel]:
    """The validated model and the layer of each key the file or the flags set."""

    value: M
    sources: Mapping[str, Source] = field(default_factory=dict)

    def source_of(self, key: str) -> Source:
        """The layer that set the dotted `key`; a model field neither layer set is DEFAULT; anything else raises KeyError."""
        if key in self.sources:
            return self.sources[key]
        if key.split(".", 1)[0] in self.value.__class__.model_fields:
            return Source.DEFAULT
        raise KeyError(key)


def _leaves(table: Mapping[str, object], prefix: str = "") -> dict[str, object]:
    found: dict[str, object] = {}
    for name, value in table.items():
        path = f"{prefix}{name}"
        found.update(_leaves(value, f"{path}.") if isinstance(value, dict) and value else {path: value})
    return found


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
    """A model class plus the reasons a refusal can take; `load` is pure: text, flags and home in, a value out.

    `toml` is the reason for text that is not TOML; `default` is the reason for any pydantic error type `by_error` does not name
    (`by_error` maps pydantic's error types, e.g. "extra_forbidden", "int_type", a `PydanticCustomError` type, to a member).
    Build the model with `ConfigDict(extra="forbid")` so an unknown key is refused. No environment variable is read.
    """

    model: type[M]
    toml: R
    default: R
    by_error: Mapping[str, R] = field(default_factory=dict)

    def load(self, text: str | None, flags: Mapping[str, object] | None = None, home: Path | None = None) -> Loaded[M] | Refused[R]:
        """The file's text (None: no file), then the flags (a None value names no flag), over the model's defaults.

        Every given value is checked, the file's too when a flag overrides it; the first error stops.
        """
        try:
            table = tomllib.loads(text or "")
        except tomllib.TOMLDecodeError as error:
            return Refused(self.toml, "", str(error))
        context: dict[str, object] = {"home": home}
        from_file = _leaves(table)
        given = {key: value for key, value in (flags or {}).items() if value is not None}
        # The file layer alone first: a key it sets must be valid even when a flag replaces it; a field it omits is not its fault.
        alone = self._validated(from_file, context)
        errors = [item for item in alone if item["type"] != _MISSING] if isinstance(alone, list) else []
        merged = self._validated({**from_file, **given}, context)
        if isinstance(merged, list):
            errors += merged
        elif not errors:
            return Loaded(merged, dict.fromkeys(from_file, Source.FILE) | dict.fromkeys(given, Source.FLAG))
        first = errors[0]
        return Refused(self.by_error.get(first["type"], self.default), ".".join(str(part) for part in first["loc"]), first["msg"])

    def _validated(self, leaves: Mapping[str, object], context: dict[str, object]) -> M | list[ErrorDetails]:
        try:
            return self.model.model_validate(_nested(leaves), context=context)
        except ValidationError as error:
            return error.errors()
