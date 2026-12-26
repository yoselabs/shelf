from __future__ import annotations

from collections.abc import Hashable
from typing import TYPE_CHECKING, cast

from yaml_merge.two_way import IDENTITY_KEYS, merge_into

if TYPE_CHECKING:
    from collections.abc import Mapping


class _Absent:
    pass


_ABSENT = _Absent()


class MergeConflictError(ValueError):
    def __init__(self, path: tuple[Hashable, ...]) -> None:
        self.path = path
        super().__init__(f"both sides changed /{'/'.join(map(str, path))} differently")


def merge3(base: object, ours: object, theirs: object) -> object:
    merged = _merge(_plain(base), _plain(ours), _plain(theirs), ())
    if isinstance(merged, dict):
        return merge_into(ours, cast("dict[str, object]", merged))
    if isinstance(merged, list):
        return merge_into(ours, cast("list[object]", merged))
    return merged


def _merge(base: object, ours: object, theirs: object, path: tuple[Hashable, ...]) -> object:
    if theirs in (ours, base):
        return ours
    if base == ours:
        return theirs
    if isinstance(ours, dict) and isinstance(theirs, dict):
        return _merge_maps(_mapping(base), cast("dict[Hashable, object]", ours), cast("dict[Hashable, object]", theirs), path)
    if isinstance(ours, list) and isinstance(theirs, list):
        keyed = _by_identity(
            [cast("list[object]", base) if isinstance(base, list) else [], cast("list[object]", ours), cast("list[object]", theirs)]
        )
        if keyed is not None:
            return list(_merge_maps(keyed[0], keyed[1], keyed[2], path).values())
    raise MergeConflictError(path)


def _merge_maps(
    base: Mapping[Hashable, object],
    ours: Mapping[Hashable, object],
    theirs: Mapping[Hashable, object],
    path: tuple[Hashable, ...],
) -> dict[Hashable, object]:
    merged: dict[Hashable, object] = {}
    for key in [*ours, *(key for key in theirs if key not in ours)]:
        value = _merge(base.get(key, _ABSENT), ours.get(key, _ABSENT), theirs.get(key, _ABSENT), (*path, key))
        if value is not _ABSENT:
            merged[key] = value
    return merged


def _by_identity(sides: list[list[object]]) -> list[dict[Hashable, dict[Hashable, object]]] | None:
    entries = [entry for side in sides for entry in side]
    if not all(isinstance(entry, dict) for entry in entries):
        return None
    maps = cast("list[dict[Hashable, object]]", entries)
    for key in IDENTITY_KEYS:
        if all(key in entry and isinstance(entry[key], Hashable) for entry in maps):
            keyed = [{cast("Hashable", entry[key]): entry for entry in cast("list[dict[Hashable, object]]", side)} for side in sides]
            return keyed if all(len(index) == len(side) for index, side in zip(keyed, sides, strict=True)) else None
    return None


def _mapping(value: object) -> dict[Hashable, object]:
    return cast("dict[Hashable, object]", value) if isinstance(value, dict) else {}


def _plain(value: object) -> object:
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in cast("dict[Hashable, object]", value).items()}
    if isinstance(value, list):
        return [_plain(item) for item in cast("list[object]", value)]
    return value


__all__ = ["MergeConflictError", "merge3"]
