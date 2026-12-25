"""The real comments of a file, by its language: never a string, a docstring or a document.

Python is tokenized. A hash language (shell, just, YAML, TOML, Dockerfile, anything unknown) and a C-like one (JS, TS, CSS) are
read line by line with quotes skipped. An unclosed quote is read as a plain character, so an apostrophe cannot hide the rest of a
line. No state crosses lines there: a marker inside a multi-line string counts, which only ever fails closed.
"""

from __future__ import annotations

import io
import json
import re
import tokenize
from dataclasses import dataclass
from pathlib import PurePosixPath

PYTHON, HASH, C_LIKE = "python", "hash", "c"
# Not a comment: `@no_type_check` switches a type checker off from code.
CODE = "code"
NO_TYPE_CHECK = "no_type_check"

_DOCS = frozenset({".md", ".mdx", ".markdown", ".rst", ".txt", ".adoc"})
_C_LIKE = frozenset(
    {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts", ".css", ".scss", ".less", ".json", ".jsonc", ".json5"}
    | {".vue", ".svelte", ".astro", ".html", ".htm", ".cs", ".gd"}
)
_PYTHON = frozenset({".py", ".pyi", ".pyw"})
_C_OPENERS = ("//", "/*", "<!--")
_QUOTES = "\"'`"


@dataclass(frozen=True)
class Comment:
    """One comment without its opening marker. `leading`: a Python comment on a line of its own above the first code."""

    family: str
    text: str
    leading: bool = False


def family(path: str, text: str) -> str | None:
    """The language `path` is read as; None for a document."""
    suffix = PurePosixPath(path).suffix.lower()
    if suffix in _DOCS:
        return None
    if suffix in _PYTHON or suffix == ".ipynb" or (not suffix and re.match(r"#!.*\bpython", text)):
        return PYTHON
    return C_LIKE if suffix in _C_LIKE else HASH


def _openers_at(line: str, start: int, language: str) -> int | None:
    """Length of the comment opener at `start`, or None."""
    if language == C_LIKE:
        return next((len(o) for o in _C_OPENERS if line.startswith(o, start)), None)
    # `${#x}` and `$#` are no comments: a shell comment starts a word.
    return 1 if line[start] == "#" and (start == 0 or line[start - 1] in " \t;&|()`") else None


def _closing(line: str, start: int) -> int | None:
    """Where the quote opened at `start` closes, or None when it does not on this line."""
    quote, i = line[start], start + 1
    while i < len(line):
        if line[i] == "\\" and quote != "'":
            i += 2
            continue
        if line[i] == quote:
            return i
        i += 1
    return None


def _line_comment(line: str, language: str) -> str | None:
    """The comment on `line`, opener removed, or None."""
    stripped = line.lstrip()
    if language == C_LIKE and stripped.startswith("*"):  # the continuation line of a block comment
        return stripped.lstrip("*/")
    i = 0
    while i < len(line):
        if line[i] == "\\":
            i += 2
            continue
        if line[i] in _QUOTES and (end := _closing(line, i)) is not None:
            i = end + 1
            continue
        if (length := _openers_at(line, i, language)) is not None:
            return line[i + length :]
        i += 1
    return None


def _by_line(text: str, language: str, reads_as: str) -> list[Comment]:
    return [Comment(reads_as, found) for line in text.splitlines() if (found := _line_comment(line, language)) is not None]


def _tokenized(text: str) -> list[Comment]:
    out: list[Comment] = []
    code_seen = False
    layout = {tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENCODING, tokenize.ENDMARKER}
    try:
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            if token.type == tokenize.COMMENT:
                own = not token.line[: token.start[1]].strip()
                out.append(Comment(PYTHON, token.string[1:], own and not code_seen))
            elif token.type == tokenize.NAME and token.string == NO_TYPE_CHECK:
                out.append(Comment(CODE, NO_TYPE_CHECK))
                code_seen = True
            elif token.type not in layout and not (token.type == tokenize.STRING and not code_seen):  # a docstring precedes code
                code_seen = True
    except (tokenize.TokenError, SyntaxError, ValueError):
        # A file Python cannot tokenize still has its lines; every `#` counts, which only fails closed.
        return [Comment(PYTHON, line.split("#", 1)[1]) for line in text.splitlines() if "#" in line]
    return out


def _notebook(text: str) -> list[Comment]:
    try:
        cells = json.loads(text)["cells"]
        sources = ["".join(cell["source"]) for cell in cells if cell["cell_type"] == "code"]
    except (ValueError, KeyError, TypeError):
        return _by_line(text, HASH, PYTHON)
    return [comment for source in sources for comment in _tokenized(source)]


def comments(path: str, text: str) -> list[Comment]:
    """Every comment of the file, in the language its name (or shebang) says; none for a document."""
    language = family(path, text)
    if language is None:
        return []
    if path.lower().endswith(".ipynb"):
        return _notebook(text)
    return _tokenized(text) if language == PYTHON else _by_line(text, language, language)
