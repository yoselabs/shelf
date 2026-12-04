"""jsonl_log.follow: the inode-aware cursor, byte-bounded reads, replacement and truncation."""

from __future__ import annotations

import io
from typing import TYPE_CHECKING

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from jsonl_log import START, Cursor, ScanLimitError, follow, last_matching, read_from, snapshot, tail
from jsonl_log.cursor import decode_object, read_window, tail_of

if TYPE_CHECKING:
    from pathlib import Path


def _text(line: bytes) -> str:
    return line.decode("utf-8")


def _n(page: object) -> list[object]:
    return [entry.data["n"] for entry in page.entries]  # type: ignore[attr-defined]


def _write(path: Path, *numbers: int) -> None:
    with path.open("ab") as handle:
        for n in numbers:
            _ = handle.write(b'{"n": %d}\n' % n)


def test_the_cursor_text_round_trips_and_refuses_anything_else() -> None:
    cursor = Cursor(3, 77, 1024)
    assert str(cursor) == "3:77:1024"
    assert Cursor.parse(str(cursor)) == cursor
    for bad in ("", "1:2", "1:2:3:4", "a:b:c", "-1:2:3", "1:2:٣"):
        with pytest.raises(ValueError, match="not a cursor"):
            _ = Cursor.parse(bad)


def test_following_returns_only_what_came_after_the_cursor(tmp_path: Path) -> None:
    path = tmp_path / "a.jsonl"
    _write(path, 1, 2)
    first = follow(path, START, decode_object, max_bytes=1 << 16)
    assert _n(first) == [1, 2]
    assert not first.replaced
    _write(path, 3)
    second = follow(path, first.cursor, decode_object, max_bytes=1 << 16)
    assert _n(second) == [3]
    assert follow(path, second.cursor, decode_object, max_bytes=1 << 16).entries == ()


def test_a_missing_file_is_unavailable_keeps_the_cursor_and_creates_nothing(tmp_path: Path) -> None:
    path = tmp_path / "none.jsonl"
    page = follow(path, START, decode_object, max_bytes=100)
    assert (page.available, page.cursor, page.entries) == (False, START, ())
    assert not path.exists()
    _write(path, 1)
    assert _n(follow(path, page.cursor, decode_object, max_bytes=100)) == [1]  # START adopts the file that appears


def test_a_replaced_file_answers_replaced_with_its_fresh_tail(tmp_path: Path) -> None:
    path = tmp_path / "a.jsonl"
    _write(path, 1, 2)
    cursor = follow(path, START, decode_object, max_bytes=1 << 16).cursor
    path.rename(tmp_path / "old")
    _write(path, 7, 8, 9)
    page = follow(path, cursor, decode_object, max_bytes=1 << 16, tail_n=2)
    assert page.replaced
    assert _n(page) == [8, 9]
    assert page.cursor.inode == path.stat().st_ino
    assert follow(path, page.cursor, decode_object, max_bytes=1 << 16).entries == ()


def test_a_truncated_file_answers_replaced(tmp_path: Path) -> None:
    path = tmp_path / "a.jsonl"
    _write(path, 1, 2, 3)
    cursor = follow(path, START, decode_object, max_bytes=1 << 16).cursor
    path.write_bytes(b'{"n": 9}\n')
    page = follow(path, cursor, decode_object, max_bytes=1 << 16)
    assert page.replaced
    assert _n(page) == [9]


def test_a_torn_last_line_waits_and_an_undecodable_line_is_skipped(tmp_path: Path) -> None:
    path = tmp_path / "a.jsonl"
    path.write_bytes(b'{"n": 1}\nnot json\n{"n"')
    page = follow(path, START, decode_object, max_bytes=1 << 16)
    assert _n(page) == [1]
    assert page.cursor.offset == len(b'{"n": 1}\nnot json\n')
    with path.open("ab") as handle:
        _ = handle.write(b": 2}\n")
    assert _n(follow(path, page.cursor, decode_object, max_bytes=1 << 16)) == [2]


def test_a_read_takes_at_most_max_bytes_and_the_next_page_continues(tmp_path: Path) -> None:
    path = tmp_path / "a.jsonl"
    _write(path, *range(100))
    seen: list[object] = []
    cursor = START
    pages = 0
    while True:
        page = follow(path, cursor, decode_object, max_bytes=64)
        if not page.entries:
            break
        pages += 1
        assert page.cursor.offset - (cursor.offset or 0) <= 64
        seen += _n(page)
        cursor = page.cursor
    assert seen == list(range(100))
    assert pages > 10


def test_one_line_longer_than_a_read_is_skipped_and_following_goes_on(tmp_path: Path) -> None:
    path = tmp_path / "a.jsonl"
    path.write_bytes(b"x" * 200 + b'\n{"n": 2}\n')
    got: list[object] = []
    cursor = START
    for _ in range(10):
        page = follow(path, cursor, decode_object, max_bytes=64)
        got += _n(page)
        cursor = page.cursor
    assert got == [2]
    assert cursor.offset == path.stat().st_size


def test_tail_and_read_from_take_a_byte_bound(tmp_path: Path) -> None:
    path = tmp_path / "a.jsonl"
    _write(path, *range(1000))
    window = tail(path, decode_object, 1000, max_bytes=100)
    assert 0 < len(window) < 12
    assert window[-1].data["n"] == 999
    assert all(entry.end - entry.start <= 100 for entry in window)
    entries, cursor = read_from(path, decode_object, 0, max_bytes=50)
    assert len(entries) <= 5
    assert cursor <= 50


def test_a_snapshot_stops_at_the_byte_bound_on_a_whole_line(tmp_path: Path) -> None:
    path = tmp_path / "a.jsonl"
    _write(path, *range(50))
    page = snapshot(path, decode_object, max_bytes=95)
    assert _n(page) == list(range(len(page.entries)))
    assert 0 < len(page.entries) < 50
    assert follow(path, page.cursor, decode_object, max_bytes=1 << 16).entries[0].data["n"] == len(page.entries)
    assert snapshot(tmp_path / "none", decode_object, max_bytes=9).available is False
    empty = tmp_path / "empty"
    empty.write_bytes(b"")
    assert snapshot(empty, decode_object, max_bytes=9).entries == ()


def test_last_matching_scans_newest_first_across_chunks(tmp_path: Path) -> None:
    path = tmp_path / "a.jsonl"
    path.write_bytes(b'{"k": "run", "n": 1}\n' + b'{"k": "msg", "pad": "' + b"p" * 200_000 + b'"}\n{"k": "msg"}\n{"k": "run", "n"')
    found = last_matching(path, decode_object, lambda d: d["k"] == "run", max_bytes=1 << 20)
    assert found is not None
    assert found.data["n"] == 1  # the torn last line is not a record
    assert last_matching(path, decode_object, lambda d: d["k"] == "none", max_bytes=1 << 20) is None
    assert last_matching(tmp_path / "missing", decode_object, lambda _d: True, max_bytes=9) is None


def test_last_matching_fails_loudly_when_the_bound_ends_before_the_start(tmp_path: Path) -> None:
    path = tmp_path / "a.jsonl"
    _write(path, 1)
    _write(path, *[2] * 50)
    with pytest.raises(ScanLimitError):
        _ = last_matching(path, decode_object, lambda d: d["n"] == 1, max_bytes=100)
    hit = last_matching(path, decode_object, lambda d: d["n"] == 2, max_bytes=100)
    assert hit is not None
    assert hit.data["n"] == 2


def test_any_decoder_follows(tmp_path: Path) -> None:
    path = tmp_path / "a.log"
    path.write_bytes(b"alpha\nbeta\n")
    page = follow(path, START, _text, max_bytes=100)
    assert [entry.data for entry in page.entries] == ["alpha", "beta"]


@settings(derandomize=True, max_examples=200, deadline=None)
@given(data=st.binary(max_size=400), offset=st.integers(0, 450), cap=st.integers(1, 200), n=st.integers(0, 8))
def test_read_window_and_tail_of_return_for_any_bytes_and_stay_inside_their_bounds(data: bytes, offset: int, cap: int, n: int) -> None:
    """The property for read_window and tail_of: they return, entries are whole lines, and the cursor is past a whole line only."""
    with io.BytesIO(data) as handle:
        offset = min(offset, len(data))
        entries, cursor = read_window(handle, offset, bytes, cap)
        assert offset <= cursor <= min(len(data), offset + cap)
        assert all(data[e.start : e.end] == e.data + b"\n" for e in entries)
        assert cursor == offset or cursor == offset + cap or data[cursor - 1 : cursor] == b"\n"
        found, after = tail_of(handle, len(data), bytes, n, cap)
        assert len(found) <= n
        assert all(data[e.start : e.end] == e.data + b"\n" and e.end <= len(data) and e.end - e.start <= cap for e in found)
        assert after <= len(data)
