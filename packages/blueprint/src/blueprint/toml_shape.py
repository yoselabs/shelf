"""One declared shape for the TOML blueprint reads: descriptors, and the walker that holds a parsed document to them.

A shape is data: a `Scalar` (one exact type), `Array`, `Map` (any key, one value shape), `Table` (named keys), `Union`, or `Anything`. The
walker never coerces: a key that is absent passes (absence is the reader's default to choose), a key that is present with the wrong type
is refused, and a key the shape does not name passes through untouched (newer than this blueprint, or another tool's). A bool never
satisfies an int, and an int never satisfies a string. The refusal is one typed error naming the file, the dotted path (an array
element by its index), what was expected and what was found.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time
from typing import TYPE_CHECKING

from blueprint.errors import BlueprintError

if TYPE_CHECKING:
    from collections.abc import Mapping


class TomlShapeError(BlueprintError, ValueError):
    """A parsed TOML document holds a value of the wrong type at `path`; ValueError so `init`'s refusal path reports it."""

    def __init__(self, file: str, path: str, expected: str, found: str) -> None:
        self.file, self.path, self.expected, self.found = file, path, expected, found
        super().__init__(f"{file}: {path or 'the document'} must be {expected}, found {found}")


@dataclass(frozen=True)
class Scalar:
    """One exact TOML type; `bool` is its own type and never passes as `int`."""

    kind: type
    label: str


@dataclass(frozen=True)
class Array:
    item: Shape


@dataclass(frozen=True)
class Map:
    """A table whose keys are data (extras, scripts, groups): every value holds `value`."""

    value: Shape


@dataclass(frozen=True)
class Table:
    """A table with named keys; a key not named passes through."""

    fields: Mapping[str, Shape] = field(default_factory=dict)


@dataclass(frozen=True)
class Union:
    options: tuple[Shape, ...]


@dataclass(frozen=True)
class Anything:
    """Present, any type: a value another reader judges."""


Shape = Scalar | Array | Map | Table | Union | Anything

STR = Scalar(str, "a string")
INT = Scalar(int, "an integer")
FLOAT = Scalar(float, "a float")
BOOL = Scalar(bool, "a boolean")
DATE = Scalar(date, "a date")
TIME = Scalar(time, "a time")
DATETIME = Scalar(datetime, "a datetime")

_NAMES: dict[type, str] = {
    str: "a string",
    bool: "a boolean",
    int: "an integer",
    float: "a float",
    list: "an array",
    dict: "a table",
    date: "a date",
    time: "a time",
    datetime: "a datetime",
}


def found_as(value: object) -> str:
    """What a parsed value is, in the error's words; `datetime` is checked before `date`, which it subclasses."""
    for kind in (bool, datetime, date, time, str, int, float, list, dict):
        if isinstance(value, kind):
            return _NAMES[kind]
    return type(value).__name__


def expected_of(shape: Shape) -> str:
    match shape:
        case Scalar(_, label):
            return label
        case Array():
            return "an array"
        case Map() | Table():
            return "a table"
        case Union(options):
            return " or ".join(dict.fromkeys(expected_of(o) for o in options))
        case Anything():
            return "any value"


def _accepts(shape: Scalar, value: object) -> bool:
    if shape.kind is int:
        return isinstance(value, int) and not isinstance(value, bool)
    if shape.kind is date:
        return isinstance(value, date) and not isinstance(value, datetime)
    return isinstance(value, shape.kind)


def _at(path: str, key: str | int) -> str:
    return f"{path}[{key}]" if isinstance(key, int) else (f"{path}.{key}" if path else key)


def _holds(shape: Shape, value: object) -> bool:
    try:
        walk(shape, value, "", "")
    except TomlShapeError:
        return False
    return True


def _walk_array(shape: Array, value: object, file: str, path: str) -> None:
    if not isinstance(value, list):
        raise TomlShapeError(file, path, "an array", found_as(value))
    for index, element in enumerate(value):
        walk(shape.item, element, file, _at(path, index))


def _walk_table(shape: Map | Table, value: object, file: str, path: str) -> None:
    if not isinstance(value, dict):
        raise TomlShapeError(file, path, "a table", found_as(value))
    if isinstance(shape, Map):
        for key, entry in value.items():
            walk(shape.value, entry, file, _at(path, key))
        return
    for key, sub in shape.fields.items():
        if key in value:
            walk(sub, value[key], file, _at(path, key))


def walk(shape: Shape, value: object, file: str, path: str) -> None:
    """Raise `TomlShapeError` at the first place `value` is not `shape`; return when it is."""
    match shape:
        case Scalar() if not _accepts(shape, value):
            raise TomlShapeError(file, path, shape.label, found_as(value))
        case Array():
            _walk_array(shape, value, file, path)
        case Map() | Table():
            _walk_table(shape, value, file, path)
        case Union(options) if not any(_holds(option, value) for option in options):
            raise TomlShapeError(file, path, expected_of(shape), found_as(value))


def check(shape: Shape, document: object, file: str) -> dict[str, object]:
    """`document` itself when it holds `shape` (a parsed TOML document is a table), else the refusal."""
    walk(shape, document, file, "")
    return document  # type: ignore[return-value]  # walk() proved a table
