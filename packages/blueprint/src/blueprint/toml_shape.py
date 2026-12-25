from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time
from typing import TYPE_CHECKING, TypeVar

from blueprint.errors import BlueprintError

if TYPE_CHECKING:
    from collections.abc import Mapping

_Document = TypeVar("_Document")


class TomlShapeError(BlueprintError, ValueError):
    def __init__(self, file: str, path: str, expected: str, found: str) -> None:
        self.file, self.path, self.expected, self.found = file, path, expected, found
        super().__init__(f"{file}: {path or 'the document'} must be {expected}, found {found}")


@dataclass(frozen=True)
class Scalar:
    kind: type
    label: str


@dataclass(frozen=True)
class Array:
    item: Shape


@dataclass(frozen=True)
class Map:
    value: Shape


@dataclass(frozen=True)
class Table:
    fields: Mapping[str, Shape] = field(default_factory=dict)


@dataclass(frozen=True)
class Union:
    options: tuple[Shape, ...]


@dataclass(frozen=True)
class Anything:
    pass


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


def _fits(shape: Shape, value: object) -> bool:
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
    match shape:
        case Scalar() if not _accepts(shape, value):
            raise TomlShapeError(file, path, shape.label, found_as(value))
        case Array():
            _walk_array(shape, value, file, path)
        case Map() | Table():
            _walk_table(shape, value, file, path)
        case Union(options) if not any(_fits(option, value) for option in options):
            raise TomlShapeError(file, path, expected_of(shape), found_as(value))


def check(shape: Shape, document: _Document, file: str) -> _Document:
    walk(shape, document, file, "")
    return document
