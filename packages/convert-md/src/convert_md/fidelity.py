from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from convert_md.base import Fidelity

_GARBAGE_RE = re.compile(r"[�\x00-\x08\x0b\x0c\x0e-\x1f]")
_CID_TOKEN_RE = re.compile(r"\(cid:\d+\)")
_NUMERIC_LINE_RE = re.compile(r"^\s*[\d,.\-()%$¥€]{1,20}\s*$")
_TABLE_RE = re.compile(r"^\s*\|.*\|\s*$", re.MULTILINE)
_HEADING_RE = re.compile(r"^#{1,6}\s", re.MULTILINE)

_CID_LINE_FRACTION_THRESHOLD = 0.03
_NUMERIC_LINE_FRACTION_THRESHOLD = 0.35
_MIN_LINES_FOR_SHATTER_CHECK = 20


if TYPE_CHECKING:
    _Verdict = tuple[Fidelity, list[str], list[str]]


def _check_garbage(markdown: str) -> _Verdict | None:
    garbage = len(_GARBAGE_RE.findall(markdown))
    garbage_density = garbage / max(len(markdown), 1)
    if garbage_density > 0.02:
        return "partial", ["encoding"], [f"encoding_garbage_density={garbage_density:.3f}"]
    return None


def _check_cid_leak(lines: list[str]) -> _Verdict | None:
    cid_lines = sum(1 for ln in lines if _CID_TOKEN_RE.search(ln))
    cid_line_fraction = cid_lines / max(len(lines), 1)
    if cid_line_fraction > _CID_LINE_FRACTION_THRESHOLD:
        return "partial", ["encoding"], [f"cid_glyph_leak_line_fraction={cid_line_fraction:.3f}"]
    return None


def _check_shattered_table(lines: list[str]) -> _Verdict | None:
    if len(lines) < _MIN_LINES_FOR_SHATTER_CHECK:
        return None
    numeric_lines = sum(1 for ln in lines if _NUMERIC_LINE_RE.match(ln))
    numeric_line_fraction = numeric_lines / len(lines)
    if numeric_line_fraction > _NUMERIC_LINE_FRACTION_THRESHOLD:
        return "partial", ["table_structure"], [f"shattered_table_numeric_line_fraction={numeric_line_fraction:.3f}"]
    return None


def _check_yield(markdown: str, source_size: int) -> _Verdict | None:
    if source_size > 4096 and len(markdown) < source_size * 0.02:
        return "partial", ["content"], [f"low_yield={len(markdown)}/{source_size}"]
    return None


def _check_structure(markdown: str, source_size: int) -> _Verdict | None:
    has_table = bool(_TABLE_RE.search(markdown))
    has_heading = bool(_HEADING_RE.search(markdown))
    if source_size > 32768 and not has_table and not has_heading:
        return "partial", ["structure"], ["no_tables_or_headings_in_large_doc"]
    return None


def grade(*, markdown: str, source_size: int) -> tuple[Fidelity, list[str], list[str]]:
    return _grade(markdown, source_size, _check_yield(markdown, source_size))


def grade_container(*, markdown: str, source_size: int) -> tuple[Fidelity, list[str], list[str]]:
    return _grade(markdown, source_size, None)


def _grade(markdown: str, source_size: int, low_yield: _Verdict | None) -> tuple[Fidelity, list[str], list[str]]:
    stripped = markdown.strip()
    if not stripped:
        return "failed", ["all"], ["empty_output"]

    lines = [ln for ln in markdown.splitlines() if ln.strip()]
    verdict = (
        _check_garbage(markdown)
        or _check_cid_leak(lines)
        or _check_shattered_table(lines)
        or low_yield
        or _check_structure(markdown, source_size)
    )
    if verdict is not None:
        return verdict
    return "high", [], []


__all__ = ["grade", "grade_container"]
