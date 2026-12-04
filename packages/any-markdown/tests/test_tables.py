"""Pipe tables: cells split outside code spans and at unescaped pipes only; code blocks hold no tables."""

from __future__ import annotations

from any_markdown import Markdown, Table, read_tables

GLOSSARY = """# Terms

| Term | Meaning |
|------|:--------|
| `a|b` | pipe in a code span |
| x | one \\| two |
| ``c ` d`` | double-tick span |

## Later

| Term | Meaning |
| --- | --- |
| y | last |
"""


def test_reads_every_table_with_its_header_and_line() -> None:
    first, second = Markdown(GLOSSARY).tables
    assert first.header == ("Term", "Meaning")
    assert first.line == 3
    assert second.line == 11
    assert second.rows == (("y", "last"),)


def test_code_span_and_escaped_pipes_do_not_split_a_cell() -> None:
    rows = Markdown(GLOSSARY).tables[0].rows
    assert rows[0] == ("`a|b`", "pipe in a code span")
    assert rows[1] == ("x", "one \\| two")
    assert rows[2] == ("``c ` d``", "double-tick span")


def test_a_table_inside_a_fence_is_an_example_not_data() -> None:
    text = "```\n| A | B |\n|---|---|\n| 1 | 2 |\n```\n\n| C |\n|---|\n| 3 |\n"
    assert [t.header for t in Markdown(text).tables] == [("C",)]


def test_a_header_without_a_matching_delimiter_row_is_not_a_table() -> None:
    assert Markdown("| A | B |\n|---|\n| 1 | 2 |\n").tables == ()
    assert Markdown("just | prose\nmore\n").tables == ()


def test_rows_keep_the_cell_count_they_were_written_with() -> None:
    (table,) = read_tables("| A | B |\n|---|---|\n| only |\n| 1 | 2 | 3 |\n")
    assert table == Table(header=("A", "B"), rows=(("only",), ("1", "2", "3")), line=1)


def test_the_body_ends_at_the_first_line_not_starting_with_a_pipe() -> None:
    (table,) = read_tables("| A |\n|---|\n| 1 |\ntext\n| 2 |\n")
    assert table.rows == (("1",),)
