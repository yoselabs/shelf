from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass

from blueprint.errors import BlueprintError


class PatchError(BlueprintError, ValueError):
    pass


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


def statements(tokens: list[Token]) -> list[list[Token]]:
    out: list[list[Token]] = []
    current: list[Token] = []
    depth = 0
    for token in tokens:
        if token.kind in {"\n", "end"} and not depth:
            if current:
                out.append(current)
            current = []
            continue
        current.append(token)
        if token.kind in {"[", "{"}:
            depth += 1
        elif token.kind in {"]", "}"}:
            depth -= 1
    return out


def headers(tokens: list[Token]) -> list[tuple[int, tuple[str, ...], bool]]:
    out = []
    depth = 0
    for at, token in enumerate(tokens):
        if token.kind == "[" and depth == 0 and (at == 0 or tokens[at - 1].kind == "\n"):
            end = next(i for i in range(at, len(tokens)) if tokens[i].kind in {"\n", "end"})
            parts = tokens[at:end]
            array = len(parts) > 1 and parts[1].kind == "["
            width = 2 if array else 1
            path = tuple(t.key() for t in parts[width:-width] if t.kind != ".")
            out.append((at, path, array))
        if token.kind in {"[", "{"}:
            depth += 1
        elif token.kind in {"]", "}"}:
            depth -= 1
    return out


def add(text: str, path: tuple[str, ...], value: str) -> str:
    spans = Spans(text)
    parent, key = path[:-1], path[-1]
    for width in range(len(parent), 0, -1):
        if ranges := spans.ranges.get(parent[:width]):
            start, end = ranges[0]
            if text[start] != "{":
                continue
            middle = text[start + 1 : end - 1]
            separator = ", " if middle.strip() else ""
            dotted = ".".join(json.dumps(part) for part in path[width:])
            return f"{text[: end - 1]}{separator}{dotted} = {value}{text[end - 1 :]}"
    line = f"{json.dumps(key)} = {value}\n"
    for at, table, array in headers(spans.tokens):
        if table == parent and not array:
            end = text.find("\n", spans.tokens[at].start)
            if end == -1:
                return f"{text}\n{line}"
            return f"{text[: end + 1]}{line}{text[end + 1 :]}"
    header = ".".join(json.dumps(part) for part in parent)
    return f"{text.rstrip()}\n\n[{header}]\n{line}"


class Spans:
    def __init__(self, text: str) -> None:
        self.tokens = lex(text)
        self.cursor = 0
        self.values: dict[tuple[str | int, ...], list[Token]] = {}
        self.keys: dict[tuple[str | int, ...], list[Token]] = {}
        self.ranges: dict[tuple[str | int, ...], list[tuple[int, int]]] = {}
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
        parts, tokens = self.spelled
        for at, token in enumerate(tokens):
            self.keys.setdefault((*prefix, *parts[: at + 1]), []).append(token)

    def array(self, path: tuple[str | int, ...]) -> None:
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
                self.value((*path, index))
            while self.current.kind == "\n":
                self.cursor += 1
            if self.current.kind == ",":
                self.cursor += 1
            elif self.current.kind != "]":
                message = f"unsupported TOML token at {self.current.start}: expected ',' or ']', found {self.current.text!r}"
                raise PatchError(message)
            index += 1

    def assignment(self, table: tuple[str | int, ...]) -> None:
        path = table + self.path()
        self.note_keys(table)
        self.take("=")
        self.value(path)

    def value(self, path: tuple[str | int, ...]) -> None:
        token = self.current
        start = token.start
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
            while self.current.kind not in ("\n", ",", "}", "]", "end"):
                self.cursor += 1
        self.ranges.setdefault(path, []).append((start, self.tokens[self.cursor - 1].end))
