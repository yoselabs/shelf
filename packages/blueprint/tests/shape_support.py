from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from blueprint.toml_shape import Anything, Array, Map, Shape, Table, TomlShapeError, Union, walk

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

_WRONG_SCALARS: tuple[object, ...] = (1, 1.5, True, "text", date(2026, 1, 1))


def _wrong_for(shape: Shape) -> Iterator[object]:
    pool: tuple[object, ...] = (*_WRONG_SCALARS, [], {})
    for value in pool:
        try:
            walk(shape, value, "", "")
        except TomlShapeError:
            yield value


def _cases(shape: Shape, path: str, wrap: Callable[[object], object]) -> Iterator[tuple[str, object]]:
    for bad in _wrong_for(shape):
        yield path, wrap(bad)
    match shape:
        case Table(fields):
            for key, sub in fields.items():
                at = f"{path}.{key}" if path else key
                yield from _cases(sub, at, lambda v, key=key: wrap({key: v}))
        case Map(item):
            yield from _cases(item, f"{path}.k", lambda v: wrap({"k": v}))
        case Array(item):
            yield from _cases(item, f"{path}[0]", lambda v: wrap([v]))
        case Union() | Anything():
            return


def shape_cases(shape: Shape) -> list[tuple[str, object]]:
    found = {(path, repr(doc)): (path, doc) for path, doc in _cases(shape, "", lambda v: v) if path}
    return sorted(found.values(), key=lambda item: (item[0], repr(item[1])))
