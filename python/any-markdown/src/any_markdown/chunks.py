from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass
from typing import TYPE_CHECKING

from any_markdown._lines import line_starts

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Sequence

    from any_markdown.sections import Section

_SPLIT_RE = re.compile(r"^#{1,6}\s", re.MULTILINE)
_MAX_UNIT = 6


@dataclass(frozen=True)
class Chunk:
    line: int
    text: str
    section: str | None = None
    headings: tuple[str, ...] = ()


def chunk(
    text: str,
    sections: Sequence[Section],
    *,
    size: int = 1100,
    overlap: int = 150,
    part: int | None = None,
    measure: Callable[[str], int] = len,
) -> list[Chunk]:
    if not text.strip():
        return []
    bounds = [m.start() for m in _SPLIT_RE.finditer(text)]
    spans: list[tuple[int, int]] = []
    if not bounds or bounds[0] != 0:
        spans.append((0, bounds[0] if bounds else len(text)))
    for i, b in enumerate(bounds):
        spans.append((b, bounds[i + 1] if i + 1 < len(bounds) else len(text)))
    starts = line_starts(text)
    long = _long_lines(text, starts, part, measure) if part is not None else set()
    out: list[Chunk] = []
    for s, e in spans:
        out.extend(_windows(text[s:e], s, starts, sections, long, size=size, overlap=overlap))
    return out


def _long_lines(text: str, starts: list[int], part: int, measure: Callable[[str], int]) -> set[int]:
    ends = [*starts[1:], len(text)]
    spans = enumerate(zip(starts, ends, strict=True))
    return {i + 1 for i, (a, b) in spans if b - a > part // _MAX_UNIT and measure(text[a:b]) > part}


def _windows(
    segment: str, base: int, starts: list[int], sections: Sequence[Section], long: Collection[int], *, size: int, overlap: int
) -> list[Chunk]:
    chunks: list[Chunk] = []
    start = 0
    n = len(segment)
    while start < n:
        end = min(start + size, n)
        piece = segment[start:end].strip()
        if piece:
            line = bisect_right(starts, base + start)
            around = [s for s in sections if s.start <= base + start < s.end]
            last = line + piece.count("\n")
            if line in long and last == line:
                a = base + start - starts[line - 1]
                section = f"lines:{line}:{a}-{a + end - start}"
            else:
                section = around[-1].id if around else f"lines:{line}-{last}"
            chunks.append(Chunk(line=line, text=piece, section=section, headings=tuple(s.heading for s in around)))
        if end == n:
            break
        start = end - overlap
    return chunks


__all__ = ["Chunk", "chunk"]
