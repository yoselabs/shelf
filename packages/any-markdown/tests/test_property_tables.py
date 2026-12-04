"""Property tests for the pipe-table reader: total on any text, and cells survive a join/split round trip."""

from __future__ import annotations

from any_markdown.tables import cells, read_tables
from hypothesis import given, settings
from hypothesis import strategies as st

_CELL = st.text(alphabet=st.characters(blacklist_characters="|`\\\n\r", blacklist_categories=("Cs", "Z", "Cc")), min_size=1, max_size=12)


@given(text=st.text(max_size=300))
@settings(max_examples=200)
def test_property_reading_any_text_never_raises_and_lines_are_in_range(text: str) -> None:
    tables = read_tables(text)
    assert all(1 <= table.line <= len(text.splitlines()) for table in tables)
    assert [t.line for t in tables] == sorted(t.line for t in tables)


@given(row=st.lists(_CELL, min_size=1, max_size=6))
@settings(max_examples=200)
def test_property_cells_round_trip_a_joined_row(row: list[str]) -> None:
    stripped = tuple(cell.strip() for cell in row)
    assert all(stripped)
    assert cells("| " + " | ".join(row) + " |") == stripped


@given(rows=st.lists(st.lists(_CELL, min_size=2, max_size=2), max_size=5))
@settings(max_examples=100)
def test_property_a_generated_table_reads_back_its_rows(rows: list[list[str]]) -> None:
    lines = ["| A | B |", "|---|---|", *("| " + " | ".join(r) + " |" for r in rows)]
    (table,) = read_tables("\n".join(lines))
    assert table.rows == tuple(tuple(c.strip() for c in r) for r in rows)
