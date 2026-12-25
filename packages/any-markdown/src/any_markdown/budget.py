from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from any_markdown.sections import ATX_HEADING_RE, Section, clip, find, line_parts, outline

if TYPE_CHECKING:
    from collections.abc import Callable

_BREAK = re.compile(r"^ {0,3}([-*_])( *\1){2,} *$")
_COMMENT = re.compile(r"^\s*<!--.*-->\s*$")
_YAML_BLOCK = re.compile(r"\A---[ \t]*\n(?:(?:[\w-]+:.*|[ \t-].*)\n)+---[ \t]*\n?\Z")


@dataclass(frozen=True)
class View:
    body: str
    outline: list[Section] | None
    truncated: bool


def _default_row_cost(measure: Callable[[str], int]) -> Callable[[Section], int]:
    return lambda row: measure(row.id) + measure(row.heading) + 8


@dataclass(frozen=True)
class Budget:
    lead: int
    measure: Callable[[str], int] = len
    row_cost: Callable[[Section], int] | None = field(default=None)

    def row(self, row: Section) -> int:
        return (self.row_cost or _default_row_cost(self.measure))(row)

    def line_parts(self, text: str, part: int, *, base_line: int = 1) -> list[Section]:
        return line_parts(text, part, measure=self.measure, base_line=base_line)

    def hint(self, body: str, *, part: int, limit: int = 20) -> list[str]:
        rows = outline(body) or self.line_parts(body, part)
        return [r.id for r in rows[:limit]]

    def lead_of(self, body: str, budget: int | None = None) -> str:
        start, end = self._lead_span(body, self.lead if budget is None else budget)
        return body[start:end]

    def view(self, body: str, budget: int, *, part: int, room: int | None = None, base_line: int = 1) -> View:
        if self.measure(body) <= budget:
            return View(body=body, outline=None, truncated=False)
        room = budget if room is None else room
        lead_start, lead_end = self._lead_span(body, min(self.lead, room))
        shown = body[lead_start:lead_end]
        rows = outline(body)
        if rows and not body[: rows[0].start].strip():
            top = min(r.level for r in rows)
            tops = [r for r in rows if r.level == top]
            if len(tops) == 1 and tops[0].end == len(body):
                rows = rows[1:]
        filled = self._filled(body, lead_start, lead_end, rows, room, part=part, base_line=base_line)
        if filled is not None:
            return filled
        if not rows:
            return View(body=shown, outline=self.line_parts(body, part, base_line=base_line), truncated=True)
        head: list[Section] = []
        preamble = body[: rows[0].start]
        if body[lead_end : rows[0].start].strip() and _meaningful(preamble):
            head = self.line_parts(preamble, part, base_line=base_line)
        return View(body=shown, outline=self._fit(body, head, rows, room - self.measure(shown), part, base_line=base_line), truncated=True)

    def section_view(self, body: str, id_: str, budget: int, *, part: int, room: int | None = None) -> View | None:
        found = find(body, id_)
        if found is None:
            return None
        start, end = found.start, found.end
        view = self.view(body[start:end], budget, room=room, part=part, base_line=body[:start].count("\n") + 1)
        if view.outline is None:
            return view
        body_ids = {row.start: row.id for row in outline(body)}
        rows = [replace(row, id=body_ids.get(start + row.start, row.id)) if row.level else row for row in view.outline]
        return View(body=view.body, outline=rows, truncated=view.truncated)

    def _lead_span(self, body: str, budget: int) -> tuple[int, int]:
        blocks = _blocks(body)
        while blocks and (not _meaningful(text := body[blocks[0][0] : blocks[0][1]]) or _YAML_BLOCK.match(text)):
            blocks.pop(0)
        if not blocks or budget <= 0:
            return 0, 0
        start, end, prose = blocks[0][0], blocks[0][0], False
        for b_start, b_end in blocks:
            text = body[b_start:b_end]
            if prose and _is_heading_block(text):
                break
            if self.measure(body[start:b_end]) > budget:
                if not prose:
                    end = start + len(clip(body[start:b_end], budget, measure=self.measure))
                break
            end = b_end
            prose = prose or _has_prose(text)
        return start, end

    def _filled(
        self, body: str, lead_start: int, lead_end: int, rows: list[Section], room: int, *, part: int, base_line: int
    ) -> View | None:
        skipped = body[:lead_start]
        head: list[Section] = self.line_parts(skipped, part, base_line=base_line) if _meaningful(skipped) else []
        room -= sum(self.row(r) for r in head)
        if rows:
            tail = [0] * (len(rows) + 1)
            for i in range(len(rows) - 1, -1, -1):
                tail[i] = tail[i + 1] + self.row(rows[i])
            best: int | None = None
            size, at = 0, lead_start
            for i, row in enumerate(rows):
                size += self.measure(body[at : row.start])
                at = row.start
                if row.start > lead_end and size + tail[i] <= room:
                    best = i
            if best is None:
                return None
            cut = rows[best].start
            grown = self._into_section(body, lead_start, cut, rows, best, room=room - tail[best + 1], part=part, base_line=base_line)
            if grown is not None:
                end, parts = grown
                return View(body=body[lead_start:end], outline=[*head, *parts, *rows[best + 1 :]], truncated=True)
            return View(body=body[lead_start:cut], outline=[*head, *rows[best:]], truncated=True)
        rest_cost = sum(self.row(r) for r in self.line_parts(body[lead_end:], part))
        end = lead_start + len(self._whole_lines(body[lead_start:], room - rest_cost))
        if end <= lead_end:
            return None
        rest = self.line_parts(body[end:], part, base_line=base_line + body[:end].count("\n"))
        shown = body[lead_start:end]
        if self.measure(shown) + sum(self.row(r) for r in rest) > room:
            return None
        return View(body=shown, outline=[*head, *rest], truncated=True)

    def _into_section(
        self, body: str, lead_start: int, cut: int, rows: list[Section], i: int, *, room: int, part: int, base_line: int
    ) -> tuple[int, list[Section]] | None:
        stop = rows[i + 1].start if i + 1 < len(rows) else rows[i].end
        own = body[cut:stop]
        opening = self.measure(body[lead_start:cut])
        taken = self._whole_lines(own, room - opening - sum(self.row(r) for r in self.line_parts(own, part)))
        if not taken.strip() or (ATX_HEADING_RE.match(taken.strip()) and "\n" not in taken.strip()):
            return None
        end = cut + len(taken)
        parts = self.line_parts(body[end:stop], part, base_line=base_line + body[:end].count("\n")) if end < stop else []
        if opening + self.measure(taken) + sum(self.row(r) for r in parts) > room:
            return None
        return end, parts

    def _whole_lines(self, text: str, budget: int) -> str:
        taken, size = 0, 0
        for line in text.splitlines(keepends=True):
            size += self.measure(line)
            if size > budget:
                break
            taken += len(line)
        return text[:taken]

    def _fit(self, body: str, head: list[Section], rows: list[Section], room: int, part: int, *, base_line: int) -> list[Section]:

        def cost(rs: list[Section]) -> int:
            return sum(self.row(r) for r in [*head, *rs])

        while cost(rows) > room and len({r.level for r in rows}) > 1:
            deepest = max(r.level for r in rows)
            rows = [r for r in rows if r.level != deepest]
        if cost(rows) <= room:
            return [*head, *rows]
        return self.line_parts(body, part, base_line=base_line)


def _blocks(text: str) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    start: int | None = None
    offset = 0
    for line in text.splitlines(keepends=True):
        if line.strip():
            if start is None:
                start = offset
        elif start is not None:
            out.append((start, offset))
            start = None
        offset += len(line)
    if start is not None:
        out.append((start, offset))
    return out


def _filler(line: str) -> bool:
    return not line.strip() or bool(_BREAK.match(line)) or bool(_COMMENT.match(line))


def _meaningful(text: str) -> bool:
    return any(not _filler(line) for line in text.splitlines())


def _has_prose(text: str) -> bool:
    return any(not _filler(line) and not ATX_HEADING_RE.match(line) for line in text.splitlines())


def _is_heading_block(text: str) -> bool:
    return bool(ATX_HEADING_RE.match(text.splitlines()[0])) if text else False


__all__ = ["Budget", "View"]
