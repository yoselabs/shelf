from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, cast, overload

from ruamel.yaml.comments import CommentedMap, CommentedSeq

if TYPE_CHECKING:
    from collections.abc import Hashable, Sequence

    from ruamel.yaml.tokens import CommentToken

IDENTITY_KEYS: tuple[str, ...] = ("name", "id", "key")


@overload
def merge_into(existing: object, payload: Mapping[str, object]) -> Mapping[str, object]: ...
@overload
def merge_into(existing: object, payload: Sequence[object]) -> Sequence[object]: ...
def merge_into(existing: object, payload: Mapping[str, object] | Sequence[object]) -> Mapping[str, object] | Sequence[object]:
    if not isinstance(payload, Mapping):
        return _merged_list(existing, payload) if isinstance(existing, CommentedSeq) else payload
    if not isinstance(existing, CommentedMap):
        return payload
    _merge_mapping(existing, payload)
    return existing


def _merge_mapping(target: CommentedMap, payload: Mapping[str, object]) -> None:
    for key in [k for k in _keys(target) if k not in payload]:
        _drop_leading_comment(target, key)
        del target[key]
    for key, value in payload.items():
        if key in target:
            target[key] = _merged_value(target[key], value)
        else:
            target[key] = value


def _drop_leading_comment(target: CommentedMap, key: str) -> None:
    keys = _keys(target)
    index = keys.index(key)
    if index == 0:
        if target.ca.comment:
            target.ca.comment[1] = None
        return
    token = cast("CommentToken | None", target.ca.items.get(keys[index - 1], [None, None, None, None])[2])
    if token is None:
        return
    own_line, _, _rest = token.value.partition("\n")
    kept = "" if token.value.startswith("\n") else f"{own_line}\n"
    if kept:
        token.value = kept
    else:
        del target.ca.items[keys[index - 1]]


def _merged_value(current: object, incoming: object) -> object:
    if isinstance(current, CommentedMap) and isinstance(incoming, dict):
        _merge_mapping(current, incoming)
        return current
    if isinstance(current, CommentedSeq) and isinstance(incoming, list):
        return _merged_list(current, incoming)
    return incoming


def _merged_list(current: CommentedSeq, incoming: Sequence[object]) -> CommentedSeq:
    sources = _sources(current, incoming)
    merged: list[object] = [
        item if source is None else _merged_value(current[source], item) for item, source in zip(incoming, sources, strict=True)
    ]
    was: dict[int, object] = dict(cast("dict[int, object]", current.ca.items))
    current[:] = merged
    current.ca.items.clear()
    current.ca.items.update({i: was[source] for i, source in enumerate(sources) if source in was})
    return current


def _sources(current: CommentedSeq, incoming: Sequence[object]) -> list[int | None]:
    key = _identity_key(current, incoming)
    if key is None:
        return [i if i < len(current) else None for i in range(len(incoming))]
    by_identity: dict[Hashable, int] = {entry[key]: i for i, entry in enumerate(_maps(_entries(current)))}
    return [by_identity.get(cast("Mapping[str, object]", item)[key]) for item in incoming]


def _identity_key(current: CommentedSeq, incoming: Sequence[object]) -> str | None:
    entries: list[object] = [*_entries(current), *incoming]
    if not entries or not all(isinstance(entry, dict) for entry in entries):
        return None
    maps = _maps(entries)
    return next((key for key in IDENTITY_KEYS if all(key in entry for entry in maps)), None)


def _keys(mapping: CommentedMap) -> list[str]:
    return cast("list[str]", list(mapping))


def _maps(entries: Sequence[object]) -> list[dict[Hashable, Hashable]]:
    return cast("list[dict[Hashable, Hashable]]", list(entries))


def _entries(sequence: CommentedSeq) -> list[object]:
    return cast("list[object]", list(sequence))


__all__ = ["IDENTITY_KEYS", "merge_into"]
