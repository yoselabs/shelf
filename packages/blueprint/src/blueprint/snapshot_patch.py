"""Pure, verified TOML string-token replacement for reviewed snapshot edits."""

from __future__ import annotations

import copy
import json
import math
import re
import tomllib
from dataclasses import dataclass
from typing import TYPE_CHECKING, NoReturn

from blueprint.toml_spans import PatchError, Spans, Token, lex

if TYPE_CHECKING:
    from collections.abc import Sequence

    from blueprint.migration import Entry

__all__ = ["Edit", "KeyEdit", "PatchError", "edits_from_entries", "patch"]

_SOURCES = ("tool", "uv", "sources")
_BARE_KEY = re.compile(r"[A-Za-z0-9_-]+")


@dataclass(frozen=True)
class Edit:
    """A string value's table, key, and reviewed old and new semantic values."""

    table: tuple[str | int, ...]
    key: str | int
    before: str
    after: str

    @property
    def selector(self) -> tuple[str | int, ...]:
        return (*self.table, self.key)


@dataclass(frozen=True)
class KeyEdit(Edit):
    """The rename of a table key (`before` -> `after`) wherever the file spells it: an inline-table entry, a header, a dotted key."""


def _label(selector: tuple[str | int, ...]) -> str:
    return ".".join(map(str, selector))


def edits_from_entries(entries: Sequence[Entry]) -> tuple[Edit, ...]:
    """Convert supplied ready field entries; the caller owns approval and file grouping."""
    edits = []
    for entry in entries:
        parts = _selector_path(entry.selector)
        if (
            entry.status != "ready"
            or entry.kind not in ("dependency", "file", "tool")
            or entry.before is None
            or entry.after is None
            or len(parts) < 2
        ):
            message = f"unsupported patch entry {entry.id!r}: {entry.selector!r}"
            raise PatchError(message)
        renames_key = parts[:-1] == _SOURCES and parts[-1] == entry.before
        edits.append((KeyEdit if renames_key else Edit)(tuple(parts[:-1]), parts[-1], entry.before, entry.after))
    return tuple(edits)


def _selector_path(selector: str) -> tuple[str | int, ...]:
    """Keys joined by dots, each optionally followed by `[n]` array indexes."""
    tokens = lex(selector)[:-1]
    parts: list[str | int] = []
    keys: list[Token] = []
    cursor = 0
    while True:
        if cursor >= len(tokens) or tokens[cursor].kind not in ("bare", "string"):
            _refuse_selector(selector)
        keys.append(tokens[cursor])
        parts.append(tokens[cursor].key())
        cursor += 1
        while cursor < len(tokens) and tokens[cursor].kind == "[":
            index = tokens[cursor + 1 : cursor + 3]
            if len(index) < 2 or index[0].kind != "bare" or not index[0].text.isdigit() or index[1].kind != "]":
                _refuse_selector(selector)
            parts.append(int(index[0].text))
            cursor += 3
        if cursor == len(tokens):
            break
        if tokens[cursor].kind != "." or cursor + 1 == len(tokens):
            _refuse_selector(selector)
        cursor += 1
    _parse_toml(".".join(token.text for token in keys) + " = ''")
    return tuple(parts)


def _refuse_selector(selector: str) -> NoReturn:
    message = f"unsupported TOML selector {selector!r}"
    raise PatchError(message)


def _parse_toml(text: str) -> dict[str, object]:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        message = f"malformed TOML: {error}"
        raise PatchError(message) from error


def _member(container: object, part: str | int) -> object:
    """A table value by key or an array element by index; None when absent or of the wrong shape."""
    if isinstance(container, dict) and isinstance(part, str):
        return container.get(part)
    if isinstance(container, list) and isinstance(part, int) and part < len(container):
        return container[part]
    return None


def _assign(container: dict[str, object] | list[object], key: str | int, value: str) -> None:
    match container, key:
        case dict(), str():
            container[key] = value
        case list(), int():
            container[key] = value


def _edit_table(data: dict[str, object], edit: Edit) -> dict[str, object] | list[object]:
    current: dict[str, object] | list[object] = data
    ahead = (*edit.selector[1:],)
    for part, upcoming in zip(edit.table, ahead, strict=True):
        child = _member(current, part)
        if not (isinstance(child, dict) or (isinstance(child, list) and isinstance(upcoming, int))):
            message = f"{_label(edit.selector)}: expected a table at {part!r}, found {child!r}"
            raise PatchError(message)
        current = child
    return current


def _replacement(token: Token, after: str) -> str:
    if token.text.startswith("'") and "'" not in after and all(char >= " " and char != "\x7f" for char in after):
        return f"'{after}'"
    return json.dumps(after, ensure_ascii=False).replace("\x7f", "\\u007f")


def _same_toml_value(left: object, right: object) -> bool:
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(_same_toml_value(value, right[key]) for key, value in left.items())
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(_same_toml_value(a, b) for a, b in zip(left, right, strict=True))
    if isinstance(left, float) and isinstance(right, float) and math.isnan(left) and math.isnan(right):
        return True
    return left == right


def _encode_utf8(value: str, label: str) -> bytes:
    try:
        return value.encode("utf-8")
    except UnicodeEncodeError as error:
        message = f"{label} cannot be encoded as UTF-8"
        raise PatchError(message) from error


def _verify_untouched_bytes(original: bytes, result: bytes, replacements: Sequence[tuple[Token, str]]) -> None:
    # UTF-8 continuation bytes do not start a character; token offsets count characters, not bytes.
    offsets = [index for index, byte in enumerate(original) if byte & 0xC0 != 0x80]
    offsets.append(len(original))
    old_cursor = new_cursor = 0
    for token, replacement in replacements:
        start, end = offsets[token.start], offsets[token.end]
        new_start = new_cursor + start - old_cursor
        if original[old_cursor:start] != result[new_cursor:new_start]:
            message = "bytes outside approved TOML spans changed"
            raise PatchError(message)
        old_cursor, new_cursor = end, new_start + len(replacement.encode("utf-8"))
    if original[old_cursor:] != result[new_cursor:]:
        message = "bytes after approved TOML spans changed"
        raise PatchError(message)


def _key_replacement(token: Token, after: str) -> str:
    return after if token.kind == "bare" and _BARE_KEY.fullmatch(after) else _replacement(token, after)


def _rename_in(expected: dict[str, object], rename: KeyEdit, spans: Spans) -> list[tuple[Token, str]]:
    """Rename the key in the expected document and name every token that spells it, or refuse."""
    table = _edit_table(expected, rename)
    label = _label(rename.selector)
    if not isinstance(table, dict) or rename.before not in table:
        message = f"{label}: no table with the key {rename.before!r}"
        raise PatchError(message)
    if rename.after in table:
        message = f"{label}: the key {rename.after!r} already exists in the same table"
        raise PatchError(message)
    tokens = spans.keys.get(rename.selector, [])
    if not tokens:
        message = f"{label}: the key is spelled by no token the patch can address"
        raise PatchError(message)
    table[rename.after] = table.pop(rename.before)
    return [(token, _key_replacement(token, rename.after)) for token in tokens]


def patch(text: str, edits: Sequence[Edit]) -> str:
    """Replace exactly selected quoted values and rename exactly selected table keys, refusing stale, ambiguous, no-op or malformed inputs.

    Triple-quoted values become single-line string tokens, with escaped content when needed. A key rename follows the value edits, which
    name the old key, and changes every token that spells the key (a header, an inline entry, a dotted key).
    """
    original_bytes = _encode_utf8(text, "TOML text")
    original = _parse_toml(text)
    if not edits:
        return text
    for edit in edits:
        if edit.before == edit.after:
            message = f"{_label(edit.selector)}: no-op edit is not allowed"
            raise PatchError(message)
        _encode_utf8(edit.after, f"{_label(edit.selector)} replacement")
    found_spans = Spans(text)
    spans = found_spans.values
    expected = copy.deepcopy(original)
    seen: set[tuple[str | int, ...]] = set()
    replacements: list[tuple[Token, str]] = []
    for edit in (e for e in edits if not isinstance(e, KeyEdit)):
        selector = edit.selector
        label = _label(selector)
        if selector in seen:
            message = f"duplicate selector {label}"
            raise PatchError(message)
        seen.add(selector)
        matches = spans.get(selector, [])
        if len(matches) != 1:
            message = f"{label}: matched {len(matches)} quoted value spans; expected exactly 1"
            raise PatchError(message)
        table = _edit_table(expected, edit)
        found = _member(table, edit.key)
        if found != edit.before:
            message = f"{label}: expected {edit.before!r}, found {found!r}"
            raise PatchError(message)
        _assign(table, edit.key, edit.after)
        replacements.append((matches[0], _replacement(matches[0], edit.after)))
    for rename in (e for e in edits if isinstance(e, KeyEdit)):
        if rename.selector in seen:
            message = f"duplicate selector {_label(rename.selector)}"
            raise PatchError(message)
        seen.add(rename.selector)
        replacements.extend(_rename_in(expected, rename, found_spans))
    replacements.sort(key=lambda item: item[0].start)
    pieces = []
    cursor = 0
    for token, replacement in replacements:
        pieces.extend((text[cursor : token.start], replacement))
        cursor = token.end
    pieces.append(text[cursor:])
    result = "".join(pieces)
    if not _same_toml_value(_parse_toml(result), expected):
        message = "patched TOML differs from the approved semantic result"
        raise PatchError(message)
    _verify_untouched_bytes(original_bytes, _encode_utf8(result, "patched TOML"), replacements)
    return result
