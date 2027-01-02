from __future__ import annotations

import ast
import re
from typing import TYPE_CHECKING

from blueprint.errors import BlueprintError

if TYPE_CHECKING:
    from pathlib import Path

_NUMBER = re.compile(
    r"-?(?:0[xX][0-9a-fA-F](?:_?[0-9a-fA-F])*|0[bB][01](?:_?[01])*|0[oO][0-7](?:_?[0-7])*|"
    r"(?:\d(?:_?\d)*(?:\.(?:\d(?:_?\d)*)?)?|\.\d(?:_?\d)*)(?:[eE][+-]?\d(?:_?\d)*)?)"
)
_TOKEN = re.compile(
    r"\s+|//[^\n]*|/\*[\s\S]*?\*/|'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"|" + _NUMBER.pattern + r"|[\w$]+|[^\s]",
    re.UNICODE,
)
_STRING = re.compile(r"['\"]")
_IDENTIFIER = re.compile(r"[A-Za-z_$][\w$]*\Z")


class StaticConfigError(BlueprintError, ValueError):
    pass


class _Literal:
    def __init__(self, tokens: list[str]) -> None:
        self.tokens = tokens
        self.at = 0

    def take(self) -> str:
        if self.at >= len(self.tokens):
            raise StaticConfigError
        lexeme = self.tokens[self.at]
        self.at += 1
        return lexeme

    def expect(self, lexeme: str) -> None:
        if self.take() != lexeme:
            raise StaticConfigError

    def value(self) -> object:
        lexeme = self.take()
        if lexeme == "{":
            return self.table()
        if lexeme == "[":
            out: list[object] = []
            while self.tokens[self.at] != "]":
                out.append(self.value())
                if self.tokens[self.at] != "]":
                    self.expect(",")
            self.expect("]")
            return out
        if _STRING.match(lexeme):
            return ast.literal_eval(lexeme)
        if lexeme in {"true", "false", "null"}:
            return {"true": True, "false": False, "null": None}[lexeme]
        if _NUMBER.fullmatch(lexeme):
            number = lexeme.replace("_", "")
            if number.removeprefix("-").lower().startswith(("0x", "0b", "0o")):
                return int(number, 0)
            return float(number) if any(c in number for c in ".eE") else int(number)
        raise StaticConfigError

    def table(self) -> dict[str, object]:
        out: dict[str, object] = {}
        while self.tokens[self.at] != "}":
            lexeme = self.take()
            key = ast.literal_eval(lexeme) if _STRING.match(lexeme) else lexeme
            if not isinstance(key, str) or (not _STRING.match(lexeme) and not _IDENTIFIER.fullmatch(lexeme)) or key in out:
                raise StaticConfigError
            self.expect(":")
            out[key] = self.value()
            if self.tokens[self.at] != "}":
                self.expect(",")
        self.expect("}")
        return out


def read(path: Path) -> dict[str, object]:
    tokens = [
        m.group()
        for m in _TOKEN.finditer(path.read_text(encoding="utf-8"))
        if not m.group().isspace() and not m.group().startswith(("//", "/*"))
    ]
    starts = [i + 2 for i in range(len(tokens) - 1) if tokens[i : i + 2] == ["export", "default"]]
    common = [i + 4 for i in range(len(tokens) - 3) if tokens[i : i + 4] == ["module", ".", "exports", "="]]
    if len(starts + common) != 1:
        raise StaticConfigError
    parser = _Literal(tokens)
    parser.at = (starts + common)[0]
    wrapped = tokens[parser.at : parser.at + 2] == ["defineConfig", "("]
    if wrapped:
        parser.at += 2
    try:
        value = parser.value()
        if wrapped:
            parser.expect(")")
        if any(t != ";" for t in tokens[parser.at :]) or not isinstance(value, dict):
            raise StaticConfigError
    except (IndexError, SyntaxError, ValueError) as exc:
        raise StaticConfigError from exc
    return value
