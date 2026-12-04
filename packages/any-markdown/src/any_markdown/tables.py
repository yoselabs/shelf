"""Pipe tables read out of a document, cells as authored.

A table is a header row, a delimiter row (``---``, ``:--``, ``--:``) with as many cells, and the
body rows after it that start with ``|``. Cells are split at pipes that sit outside an inline code
span and are not escaped (``\\|``); the backtick-run rule is the one authors expect, though GFM
itself splits inside a code span. Cell text is the source between the pipes, stripped: escapes,
emphasis and code are left as written, so a caller that wants the rendered text renders it.

Tables inside a fenced, indented or HTML block are examples, not data, and are not read.
A row keeps the cell count it was written with, so a caller that requires every row to match its
header compares ``len(row)`` to ``len(table.header)`` itself.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

_DELIMITER_RE = re.compile(r":?-+:?")


@dataclass(frozen=True, slots=True)
class Table:
    """One pipe table: its header cells, its body rows, and the 1-based line its header is on."""

    header: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    line: int


def cells(line: str) -> tuple[str, ...]:
    """The cells of one table row: split at pipes outside code spans, escapes kept, edge pipes dropped."""
    text = line.strip()
    parts: list[str] = []
    part: list[str] = []
    code = 0
    index = 0
    while index < len(text):
        char = text[index]
        if char == "\\" and index + 1 < len(text):
            part.append(text[index : index + 2])
            index += 2
        elif char == "`":
            end = index
            while end < len(text) and text[end] == "`":
                end += 1
            width = end - index
            code = (0 if width == code else code) if code else width
            part.append(text[index:end])
            index = end
        elif char == "|" and not code:
            parts.append("".join(part).strip())
            part = []
            index += 1
        else:
            part.append(char)
            index += 1
    parts.append("".join(part).strip())
    return tuple(parts[1:-1] if text.startswith("|") and text.endswith("|") else parts)


def read_tables(text: str, *, skip: Sequence[tuple[int, int]] = ()) -> list[Table]:
    """Every pipe table in ``text``, in order; ``skip`` is half-open 0-based line ranges to pass over (code blocks)."""
    lines = text.splitlines()
    skipped = {number for first, last in skip for number in range(first, last)}
    tables: list[Table] = []
    index = 0
    while index < len(lines) - 1:
        header = cells(lines[index]) if "|" in lines[index] and index not in skipped else ()
        if header and _is_delimiter(lines[index + 1], len(header)) and index + 1 not in skipped:
            first = index
            index += 2
            body: list[tuple[str, ...]] = []
            while index < len(lines) and lines[index].lstrip().startswith("|") and index not in skipped:
                body.append(cells(lines[index]))
                index += 1
            tables.append(Table(header=header, rows=tuple(body), line=first + 1))
        else:
            index += 1
    return tables


def _is_delimiter(line: str, width: int) -> bool:
    row = cells(line)
    return len(row) == width and all(_DELIMITER_RE.fullmatch(cell) for cell in row)
