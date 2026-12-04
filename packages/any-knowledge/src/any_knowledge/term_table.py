"""Markdown pipe tables read by hand: cells split on pipes outside inline code, honouring escaped pipes and backtick runs."""

from __future__ import annotations

import re
from dataclasses import dataclass

_SEPARATOR_CELL = re.compile(r":?-{3,}:?")


class TableError(ValueError):
    """A table that is present but malformed."""


@dataclass(frozen=True)
class Table:
    """One table: its header cells, its rows, the heading (`## ...` line text) it sits under."""

    header: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    heading: str


def cells(line: str) -> tuple[str, ...]:
    """The cells of one table line; a pipe inside a backtick run or after a backslash belongs to the cell."""
    parts: list[str] = []
    part = ""
    code = 0
    index = 0
    line = line.strip()
    while index < len(line):
        char = line[index]
        if char == "\\" and index + 1 < len(line):
            part += line[index : index + 2]
            index += 2
            continue
        if char == "`":
            end = index + 1
            while end < len(line) and line[end] == "`":
                end += 1
            width = end - index
            code = (0 if width == code else code) if code else width
            part += line[index:end]
            index = end
            continue
        if char == "|" and not code:
            parts.append(part.strip())
            part = ""
        else:
            part += char
        index += 1
    parts.append(part.strip())
    return tuple(parts[1:-1] if line.startswith("|") and line.endswith("|") else parts)


def tables(text: str, first_header: tuple[str, ...]) -> list[Table]:
    """Every table whose header starts with `first_header`; a malformed one (bad separator, ragged or blank-keyed row, no rows) raises."""
    found: list[Table] = []
    lines = text.splitlines()
    heading = ""
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.startswith("#"):
            heading = line.lstrip("#").strip()
        header = cells(line)
        if header[: len(first_header)] != first_header:
            index += 1
            continue
        index += 1
        separator = cells(lines[index]) if index < len(lines) else ()
        if len(separator) != len(header) or not all(_SEPARATOR_CELL.fullmatch(cell) for cell in separator):
            message = f"table under '{heading}': malformed separator row"
            raise TableError(message)
        index += 1
        rows: list[tuple[str, ...]] = []
        while index < len(lines) and lines[index].lstrip().startswith("|"):
            row = cells(lines[index])
            if len(row) != len(header) or not row[0]:
                message = f"table under '{heading}': malformed row {lines[index].strip()[:60]!r}"
                raise TableError(message)
            rows.append(row)
            index += 1
        if not rows:
            message = f"table under '{heading}': no rows"
            raise TableError(message)
        found.append(Table(header, tuple(rows), heading))
    return found
