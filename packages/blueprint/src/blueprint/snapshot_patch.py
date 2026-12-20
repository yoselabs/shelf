"""Pure, verified TOML string-token replacement for reviewed snapshot edits."""

from __future__ import annotations

import copy
import json
import math
import tomllib
from dataclasses import dataclass
from typing import TYPE_CHECKING, NoReturn

from blueprint.errors import BlueprintError

if TYPE_CHECKING:
    from collections.abc import Sequence

    from blueprint.migration import Entry


class PatchError(BlueprintError, ValueError):
    """The requested edits cannot be applied exactly to this TOML text."""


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
        edits.append(Edit(tuple(parts[:-1]), parts[-1], entry.before, entry.after))
    return tuple(edits)


@dataclass(frozen=True)
class _Token:
    kind: str
    text: str
    start: int
    end: int

    def key(self) -> str:
        if self.kind == "string":
            value: object = tomllib.loads(f"key = {self.text}")["key"]
            if isinstance(value, str):
                return value
            message = "quoted key must be a string"
            raise PatchError(message)
        return self.text


def _string_end(text: str, start: int) -> int:
    quote = text[start]
    multiline = text.startswith(quote * 3, start)
    width = 3 if multiline else 1
    cursor = start + width
    while cursor < len(text):
        if quote == '"' and text[cursor] == "\\":
            cursor += 2
        elif text.startswith(quote * width, cursor):
            cursor += width
            if multiline:
                # TOML permits one or two quote characters before the closing triple.
                for _ in range(2):
                    if cursor < len(text) and text[cursor] == quote:
                        cursor += 1
            return cursor
        else:
            cursor += 1
    message = "unterminated TOML string"
    raise PatchError(message)


def _lex(text: str) -> list[_Token]:
    tokens = []
    cursor = 0
    punctuation = "[]=.,{}"
    while cursor < len(text):
        start = cursor
        char = text[cursor]
        if char in " \t\r":
            cursor += 1
            continue
        if char == "#":
            while cursor < len(text) and text[cursor] != "\n":
                cursor += 1
            continue
        if char in "\"'":
            cursor = _string_end(text, cursor)
            kind = "string"
        elif char in punctuation or char == "\n":
            cursor += 1
            kind = char
        else:
            while cursor < len(text) and text[cursor] not in punctuation + " \t\r\n#\"'":
                cursor += 1
            kind = "bare"
        tokens.append(_Token(kind, text[start:cursor], start, cursor))
    tokens.append(_Token("end", "", len(text), len(text)))
    return tokens


def _selector_path(selector: str) -> tuple[str | int, ...]:
    """Keys joined by dots, each optionally followed by `[n]` array indexes."""
    tokens = _lex(selector)[:-1]
    parts: list[str | int] = []
    keys: list[_Token] = []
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


class _Spans:
    def __init__(self, text: str) -> None:
        self.tokens = _lex(text)
        self.cursor = 0
        self.values: dict[tuple[str | int, ...], list[_Token]] = {}
        table: tuple[str, ...] = ()
        while self.current.kind != "end":
            if self.current.kind == "\n":
                self.cursor += 1
            elif self.current.kind == "[":
                self.cursor += 1
                array_table = self.current.kind == "["
                if array_table:
                    self.cursor += 1
                table = self.path()
                self.take("]")
                if array_table:
                    self.take("]")
            else:
                self.assignment(table)

    @property
    def current(self) -> _Token:
        return self.tokens[self.cursor]

    def take(self, kind: str) -> _Token:
        token = self.current
        if token.kind != kind:
            message = f"unsupported TOML token at {token.start}: expected {kind!r}, found {token.text!r}"
            raise PatchError(message)
        self.cursor += 1
        return token

    def path(self) -> tuple[str, ...]:
        parts = [self.current.key()]
        self.cursor += 1
        while self.current.kind == ".":
            self.cursor += 1
            parts.append(self.current.key())
            self.cursor += 1
        return tuple(parts)

    def array(self, path: tuple[str | int, ...]) -> None:
        """Index the string elements of this array; nested arrays and inline tables are consumed unindexed."""
        self.cursor += 1
        index = 0
        while True:
            while self.current.kind == "\n":
                self.cursor += 1
            if self.current.kind == "]":
                self.cursor += 1
                return
            if self.current.kind == "string":
                self.values.setdefault((*path, index), []).append(self.current)
                self.cursor += 1
            else:
                self.skip_element()
            while self.current.kind == "\n":
                self.cursor += 1
            if self.current.kind == ",":
                self.cursor += 1
            elif self.current.kind != "]":
                message = f"unsupported TOML token at {self.current.start}: expected ',' or ']', found {self.current.text!r}"
                raise PatchError(message)
            index += 1

    def skip_element(self) -> None:
        depth = 0
        while True:
            kind = self.current.kind
            if kind == "end":
                message = "unterminated TOML array"
                raise PatchError(message)
            if depth == 0 and kind in (",", "]", "\n"):
                return
            if kind in ("[", "{"):
                depth += 1
            elif kind in ("]", "}"):
                depth -= 1
            self.cursor += 1

    def assignment(self, table: tuple[str | int, ...]) -> None:
        path = table + self.path()
        self.take("=")
        self.value(path)

    def value(self, path: tuple[str | int, ...]) -> None:
        token = self.current
        if token.kind == "{":
            self.cursor += 1
            while self.current.kind != "}":
                self.assignment(path)
                if self.current.kind != "}":
                    self.take(",")
            self.cursor += 1
        elif token.kind == "[":
            self.array(path)
        elif token.kind == "string":
            self.values.setdefault(path, []).append(token)
            self.cursor += 1
        else:
            # Dates, times and numbers may contain dots and spaces; the validated document owns their grammar.
            while self.current.kind not in ("\n", ",", "}", "]", "end"):
                self.cursor += 1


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


def _replacement(token: _Token, after: str) -> str:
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


def _verify_untouched_bytes(original: bytes, result: bytes, replacements: Sequence[tuple[_Token, str]]) -> None:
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


def patch(text: str, edits: Sequence[Edit]) -> str:
    """Replace exactly selected quoted values, refusing stale, ambiguous, no-op or malformed inputs.

    Triple-quoted values become single-line string tokens, with escaped content when needed.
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
    spans = _Spans(text).values
    expected = copy.deepcopy(original)
    seen: set[tuple[str | int, ...]] = set()
    replacements: list[tuple[_Token, str]] = []
    for edit in edits:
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
