"""The tokens of a TOML text and where each key and quoted value sits in it: the spans a verified edit replaces.

A reader for exactly the shapes a reviewed edit needs (tables, inline tables, arrays of strings); everything else is consumed unindexed.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass

from blueprint.errors import BlueprintError


class PatchError(BlueprintError, ValueError):
    """The requested edits cannot be applied exactly to this TOML text."""


@dataclass(frozen=True)
class Token:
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


def string_end(text: str, start: int) -> int:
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


def lex(text: str) -> list[Token]:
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
            cursor = string_end(text, cursor)
            kind = "string"
        elif char in punctuation or char == "\n":
            cursor += 1
            kind = char
        else:
            while cursor < len(text) and text[cursor] not in punctuation + " \t\r\n#\"'":
                cursor += 1
            kind = "bare"
        tokens.append(Token(kind, text[start:cursor], start, cursor))
    tokens.append(Token("end", "", len(text), len(text)))
    return tokens


class Spans:
    def __init__(self, text: str) -> None:
        self.tokens = lex(text)
        self.cursor = 0
        self.values: dict[tuple[str | int, ...], list[Token]] = {}
        self.keys: dict[tuple[str | int, ...], list[Token]] = {}
        self.spelled: tuple[tuple[str, ...], list[Token]] = ((), [])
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
                self.note_keys(())
                self.take("]")
                if array_table:
                    self.take("]")
            else:
                self.assignment(table)

    @property
    def current(self) -> Token:
        return self.tokens[self.cursor]

    def take(self, kind: str) -> Token:
        token = self.current
        if token.kind != kind:
            message = f"unsupported TOML token at {token.start}: expected {kind!r}, found {token.text!r}"
            raise PatchError(message)
        self.cursor += 1
        return token

    def path(self) -> tuple[str, ...]:
        tokens = [self.current]
        parts = [self.current.key()]
        self.cursor += 1
        while self.current.kind == ".":
            self.cursor += 1
            tokens.append(self.current)
            parts.append(self.current.key())
            self.cursor += 1
        self.spelled = (tuple(parts), tokens)
        return tuple(parts)

    def note_keys(self, prefix: tuple[str | int, ...]) -> None:
        """Index the key tokens of the path just read, each under the path of keys up to and including it."""
        parts, tokens = self.spelled
        for at, token in enumerate(tokens):
            self.keys.setdefault((*prefix, *parts[: at + 1]), []).append(token)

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
        self.note_keys(table)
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
