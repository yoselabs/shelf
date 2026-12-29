from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING

from markdown_it import MarkdownIt

from any_markdown._lines import line_starts
from any_markdown.budget import Budget, View
from any_markdown.chunks import Chunk, chunk
from any_markdown.sections import ATX_HEADING_RE, Section, clip, find, github_outline, github_slug, line_parts, outline, slug
from any_markdown.tables import Table, read_tables

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from markdown_it.token import Token

WIKILINK_RE = re.compile(r"\[\[([^\[\]|]+)(?:\|([^\[\]]*))?\]\]")

_INLINE_CODE_RE = re.compile(r"(`+)(?:.|\n)*?\1")
_BLOCK_CODE_TOKENS = frozenset({"code_block", "fence", "html_block"})


@dataclass(frozen=True, slots=True)
class WikiLink:
    anchor: str
    name: str | None
    span: tuple[int, int]
    text: str

    @property
    def display(self) -> str:
        return self.name or self.anchor


def parse_one(value: str) -> WikiLink | None:
    text = value.strip()
    match = WIKILINK_RE.fullmatch(text)
    return None if match is None else _link(match, offset=0)


def anchor_of(value: object) -> str:
    text = str(value).strip()
    match = WIKILINK_RE.search(text)
    return match.group(1).strip() if match else text


def _link(match: re.Match[str], *, offset: int) -> WikiLink:
    return WikiLink(
        anchor=match.group(1).strip(),
        name=match.group(2),
        span=(match.start() + offset, match.end() + offset),
        text=match.group(0),
    )


class Markdown:
    def __init__(self, text: str | None = None, *, path: Path | str | None = None, encoding: str = "utf-8") -> None:
        if text is None and path is None:
            msg = "a Markdown needs either text or a path"
            raise ValueError(msg)
        self._text = text
        self._path = Path(path) if path is not None else None
        self._encoding = encoding

    @classmethod
    def from_path(cls, path: Path | str, *, encoding: str = "utf-8") -> Markdown:
        return cls(path=path, encoding=encoding)

    @property
    def path(self) -> Path | None:
        return self._path

    @property
    def text(self) -> str:
        if self._text is None:
            assert self._path is not None  # noqa: S101
            self._text = self._path.read_text(encoding=self._encoding)
        return self._text

    @cached_property
    def tokens(self) -> list[Token]:
        return MarkdownIt("commonmark").parse(self.text)

    @cached_property
    def code_spans(self) -> Sequence[tuple[int, int]]:
        text = self.text
        starts = line_starts(text)
        ranges: list[tuple[int, int]] = []
        for token in _walk(self.tokens):
            if token.type in _BLOCK_CODE_TOKENS and token.map:
                first, last = token.map
                ranges.append((starts[first], starts[last] if last < len(starts) else len(text)))
        ranges.sort()
        for match in _INLINE_CODE_RE.finditer(text):
            if not any(start <= match.start() < end for start, end in ranges):
                ranges.append((match.start(), match.end()))
        ranges.sort()
        return tuple(ranges)

    def is_code(self, position: int) -> bool:
        return any(start <= position < end for start, end in self.code_spans)

    @cached_property
    def wikilinks(self) -> Sequence[WikiLink]:
        return tuple(_link(m, offset=0) for m in WIKILINK_RE.finditer(self.text) if not self.is_code(m.start()))

    def replace_wikilinks(self, repl: Callable[[WikiLink], str]) -> Markdown:
        out: list[str] = []
        last = 0
        for link in self.wikilinks:
            start, end = link.span
            out.append(self.text[last:start])
            out.append(repl(link))
            last = end
        out.append(self.text[last:])
        return Markdown("".join(out))

    @cached_property
    def tables(self) -> Sequence[Table]:
        blocks = [(token.map[0], token.map[1]) for token in self.tokens if token.type in _BLOCK_CODE_TOKENS and token.map]
        return tuple(read_tables(self.text, skip=blocks))

    @cached_property
    def sections(self) -> Sequence[Section]:
        return tuple(outline(self.text))

    @cached_property
    def github_sections(self) -> Sequence[Section]:
        return tuple(github_outline(self.text))

    def section(self, id_: str) -> Section | None:
        return find(self.text, id_, rows=self.sections)

    def chunks(self, *, size: int = 1100, overlap: int = 150, part: int | None = None, measure: Callable[[str], int] = len) -> list[Chunk]:
        return chunk(self.text, self.sections, size=size, overlap=overlap, part=part, measure=measure)

    def __repr__(self) -> str:
        where = f" path={self._path}" if self._path is not None else ""
        return f"<Markdown{where} chars={len(self.text)}>"


def _walk(tokens: Sequence[Token]) -> list[Token]:
    out: list[Token] = []
    for token in tokens:
        out.append(token)
        if token.children:
            out.extend(_walk(token.children))
    return out


__all__ = [
    "ATX_HEADING_RE",
    "WIKILINK_RE",
    "Budget",
    "Chunk",
    "Markdown",
    "Section",
    "Table",
    "View",
    "WikiLink",
    "anchor_of",
    "clip",
    "find",
    "github_outline",
    "github_slug",
    "line_parts",
    "parse_one",
    "read_tables",
    "slug",
]
