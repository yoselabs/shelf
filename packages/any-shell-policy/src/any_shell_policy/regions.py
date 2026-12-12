"""Separate shell operators and executable substitutions from quoted data."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from any_shell_policy.lex import lex

_QUIET = re.compile(r"\d?>&(?:\d|-)(?![\w])|&?\d?>\s*/dev/null(?![\w./-])")
_OUTPUT = re.compile(r"[<>]\(|>|<>")


@dataclass(frozen=True)
class ShellText:
    """Shell text, its exposed operators (without heredoc data), and substitution bodies.

    Substitutions in `text` are replaced by empty text; quoted arguments retain their quotes.
    Bodies are unexpanded source in encounter order, including substitutions inside double quotes.
    """

    text: str
    exposed: str
    substitutions: tuple[str, ...]

    @property
    def writes(self) -> bool:
        """Exposed output redirects or process substitutions, excluding quiet redirects."""
        return _OUTPUT.search(_QUIET.sub(" ", self.exposed)) is not None


@dataclass
class _Scanner:
    source: str
    pos: int = 0
    substitutions: list[str] = field(default_factory=list)
    bodies: tuple[tuple[int, int], ...] = ()

    def scan(self, closing: str = "", *, quoted: bool, depth: int = 0) -> tuple[str, str] | None:
        if depth > 64:
            return None
        shell: list[str] = []
        exposed: list[str] = []
        while self.pos < len(self.source):
            char = self.source[self.pos]
            if char == closing:
                self.pos += 1
                return "".join(shell), "".join(exposed)
            region = self._region(quoted=quoted, depth=depth)
            if region is None:
                return None
            shell.append(region[0])
            exposed.append(region[1])
        return None if closing else ("".join(shell), "".join(exposed))

    def _region(self, *, quoted: bool, depth: int) -> tuple[str, str] | None:
        for start, end in self.bodies:
            if self.pos == start:
                self.pos = end
                return self.source[start:end], " "
        char = self.source[self.pos]
        comment_start = self.pos == 0 or self.source[self.pos - 1].isspace() or self.source[self.pos - 1] in ";|&()<>"
        if char == "\\" or (not quoted and char == "#" and comment_start):
            return self._literal(quoted=quoted)
        if self.source.startswith("$(", self.pos) or char == "`":
            if self.source.startswith("$((", self.pos):
                return None
            return self._substitution(depth)
        if char in {"'", '"', "("} and not quoted:
            return self._delimited(depth)
        self.pos += 1
        return char, " " if quoted else char

    def _delimited(self, depth: int) -> tuple[str, str] | None:
        char = self.source[self.pos]
        if char == "'":
            end = self.source.find("'", self.pos + 1)
            if end < 0:
                return None
            word = self.source[self.pos : end + 1]
            self.pos = end + 1
            return word, " "
        self.pos += 1
        inner = self.scan('"' if char == '"' else ")", quoted=char == '"', depth=depth + 1)
        if inner is None:
            return None
        return (f'"{inner[0]}"', " ") if char == '"' else (f"({inner[0]})", f"({inner[1]})")

    def _literal(self, *, quoted: bool) -> tuple[str, str]:
        if self.source[self.pos] == "#":
            end = self.source.find("\n", self.pos)
            self.pos = len(self.source) if end < 0 else end
            return "", ""
        escapes = {"$", "`", '"', "\\", "\n"}
        width = 2 if not quoted or self.source[self.pos + 1 : self.pos + 2] in escapes else 1
        word = self.source[self.pos : self.pos + width]
        self.pos += len(word)
        return word, " " * len(word)

    def _substitution(self, depth: int) -> tuple[str, str] | None:
        backtick = self.source[self.pos] == "`"
        self.pos += 1 if backtick else 2
        start = self.pos
        inner = _Scanner(self.source, self.pos, bodies=self.bodies)
        if inner.scan("`" if backtick else ")", quoted=False, depth=depth + 1) is None:
            return None
        self.pos = inner.pos
        self.substitutions.append(self.source[start : self.pos - 1])
        return "", " "


def shell_text(text: str) -> ShellText | None:
    """Separate executable regions; None for malformed quotes or unbalanced substitutions.

    Here-document bodies are data even when the delimiter is unquoted; this is an accident filter,
    not shell evaluation. Arithmetic expansion is unsupported and fails closed in classification.
    """
    lexed = lex(text)
    if lexed is None:
        return None
    scanner = _Scanner(text, bodies=tuple(lexed.bodies))
    result = scanner.scan(quoted=False)
    return None if result is None else ShellText(*result, tuple(scanner.substitutions))
