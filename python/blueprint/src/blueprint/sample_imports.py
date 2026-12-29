from __future__ import annotations

import ast
import io
import posixpath
import re
import tokenize
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

_NODE_IMPORT = re.compile(
    r"""/\*[\s\S]*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`"""
    r"""|\b(?:import\s*(?:\(\s*|(?=["']))|(?:export|import)\s+(?:[^;"'`{}]|\{[^}]*\})*?\bfrom\s*|require\s*\(\s*)"""
    r"""["'](?P<target>[^"']+)["']"""
)
_NODE_ENDINGS = ("", ".ts", ".tsx", ".js", ".jsx", ".mts", ".cts", ".mjs", ".cjs", ".json", ".vue", ".svelte")


_SAMPLE_CALL_LOOKAHEAD = 2
_SAMPLE_IMPORT_END = frozenset({";", "\n", ""})
_SAMPLE_TOKEN_NOISE = frozenset({tokenize.COMMENT, tokenize.NL, tokenize.INDENT, tokenize.DEDENT})


def _sample_python_modules(tokens: Sequence[tokenize.TokenInfo]) -> Iterator[str]:
    name: list[str] = []
    alias = False
    for token in tokens:
        if token.string == ",":
            if name:
                yield "".join(name)
            name.clear()
            alias = False
        elif token.string == "as":
            alias = True
        elif not alias and (token.type == tokenize.NAME or token.string in {".", "...", "*"}):
            name.append(token.string)
    if name:
        yield "".join(name)


def _sample_python_statement(tokens: Sequence[tokenize.TokenInfo], index: int) -> Iterator[tuple[str, int]]:
    first = tokens[index]
    end = next((i for i in range(index + 1, len(tokens)) if tokens[i].string in _SAMPLE_IMPORT_END), len(tokens))
    if first.string == "import":
        yield from ((name, first.start[0]) for name in _sample_python_modules(tokens[index + 1 : end]))
        return
    marker = next((i for i in range(index + 1, end) if tokens[i].string == "import"), None)
    if marker is not None:
        base = "".join(t.string for t in tokens[index + 1 : marker])
        yield base, first.start[0]
        yield from (
            (f"{base}{'' if base.endswith('.') else '.'}{name}", first.start[0])
            for name in _sample_python_modules(tokens[marker + 1 : end])
        )


def _sample_python_names(text: str) -> Iterator[tuple[str, int]]:
    tokens = [t for t in tokenize.generate_tokens(io.StringIO(text).readline) if t.type not in _SAMPLE_TOKEN_NOISE]
    from_imports: set[int] = set()
    for index, token in enumerate(tokens):
        if token.type != tokenize.NAME:
            continue
        if token.string == "from":
            end = next((i for i in range(index + 1, len(tokens)) if tokens[i].string in _SAMPLE_IMPORT_END), len(tokens))
            from_imports.update(i for i in range(index + 1, end) if tokens[i].string == "import")
        if token.string in {"from", "import"} and index not in from_imports:
            yield from _sample_python_statement(tokens, index)
        if token.string in {"__import__", "import_module"}:
            following = tokens[index + 1 : index + 3]
            if len(following) == _SAMPLE_CALL_LOOKAHEAD and following[0].string == "(" and following[1].type == tokenize.STRING:
                value = ast.literal_eval(following[1].string)
                if isinstance(value, str):
                    yield value, token.start[0]


def _sample_python_targets(name: str, rel: str, bases: tuple[str, ...]) -> Iterator[str]:
    level = len(name) - len(name.lstrip("."))
    module = name[level:].replace(".", "/")
    if level:
        parent = PurePosixPath(rel).parent
        for _ in range(level - 1):
            parent = parent.parent
        bases = (parent.as_posix(),)
    for base in bases:
        target = posixpath.normpath(f"{base}/{module}")
        yield target
        yield f"{target}.py"
        yield f"{target}/__init__.py"


def module_suffixes(targets: set[str]) -> set[str]:
    return {
        "/".join(parts[index:])
        for target in targets
        for ending in ("", ".py", "/__init__.py")
        for parts in (target.removesuffix(ending).split("/"),)
        for index in range(len(parts))
    }


def references(rel: str, text: str, roots: tuple[str, ...], suffixes: set[str]) -> Iterator[tuple[str, int]]:
    bases = tuple(dict.fromkeys((PurePosixPath(rel).parent.as_posix(), *(b for r in roots for b in (r, f"{r}/src")))))
    if rel.endswith((".py", ".pyi")):
        try:
            for name, line in _sample_python_names(text):
                if all(part.isidentifier() for part in name.split(".")) and name.replace(".", "/") not in suffixes:
                    continue
                yield from ((target, line) for target in _sample_python_targets(name, rel, bases))
        except (SyntaxError, ValueError, tokenize.TokenError) as error:
            message = f"{rel}: cannot inspect imports: {error}"
            raise ValueError(message) from error
    elif PurePosixPath(rel).suffix in _NODE_ENDINGS[1:]:
        for match in _NODE_IMPORT.finditer(text):
            name = match.group("target")
            if name is None or not name.startswith("."):
                continue
            target = posixpath.normpath(posixpath.join(posixpath.dirname(rel), name))
            line = text.count("\n", 0, match.start()) + 1
            for ending in _NODE_ENDINGS:
                yield f"{target}{ending}", line
                yield f"{target}/index{ending}", line
            if target.endswith((".js", ".mjs", ".cjs")):
                yield f"{posixpath.splitext(target)[0]}.ts", line
                yield f"{posixpath.splitext(target)[0]}.tsx", line
