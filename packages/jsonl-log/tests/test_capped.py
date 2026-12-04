"""CappedAppender: a total byte budget, one marker line, then nothing; shared across a resumed writer."""

from __future__ import annotations

import os
import stat
from typing import TYPE_CHECKING

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from jsonl_log import TRUNCATED, CappedAppender, read_from, truncate_utf8
from jsonl_log.cursor import decode_object

if TYPE_CHECKING:
    from pathlib import Path


def test_lines_are_written_until_the_cap_then_one_marker_and_nothing_more(tmp_path: Path) -> None:
    path = tmp_path / "e.jsonl"
    with CappedAppender.lines(path, 20) as log:
        assert log.write_json({"n": 1})
        assert log.write_json({"n": 2})
        assert [log.write_json({"n": n}) for n in range(3, 6)] == [False, False, False]
    assert path.read_bytes() == b'{"n":1}\n{"n":2}\n' + TRUNCATED
    entries, _ = read_from(path, decode_object)
    assert [e.data["n"] for e in entries] == [1, 2]  # the marker line is no record: a reader skips it


def test_the_cap_cuts_at_a_line_never_inside_a_json_record(tmp_path: Path) -> None:
    path = tmp_path / "e.jsonl"
    log = CappedAppender.lines(path, 20)
    assert log.write(b'{"a":1}\n')
    assert log.write(b'{"b":"too long to fit"}\n') is False
    assert path.read_bytes() == b'{"a":1}\n' + TRUNCATED
    assert log.truncated


def test_a_resumed_writer_shares_the_cap_and_a_marked_file_stays_closed(tmp_path: Path) -> None:
    path = tmp_path / "e.jsonl"
    first = CappedAppender.lines(path, 30)
    assert first.write(b'{"n":1}\n')
    first.close()
    second = CappedAppender.lines(path, 30)
    assert second.write(b'{"n":2}\n')
    assert second.write(b'{"n":3,"pad":"xxxxxxxxxxxxxx"}\n') is False
    second.close()
    third = CappedAppender.lines(path, 30)
    assert third.truncated
    assert third.write(b"x\n") is False
    third.close()
    assert path.read_bytes().count(TRUNCATED) == 1


def test_a_torn_last_line_is_ended_before_the_first_append(tmp_path: Path) -> None:
    path = tmp_path / "e.jsonl"
    path.write_bytes(b'{"n":1}\n{"torn"')
    with CappedAppender.lines(path, 1000) as log:
        assert log.write_json({"n": 2})
    entries, _ = read_from(path, decode_object)
    assert [e.data for e in entries] == [{"n": 1}, {"n": 2}]


def test_byte_cut_mode_keeps_the_bytes_that_fit_and_puts_the_marker_on_its_own_line(tmp_path: Path) -> None:
    path = tmp_path / "out.log"
    log = CappedAppender.raw(path, 10)
    assert log.write(b"hello") is True
    assert log.write(b"world and more") is False
    assert path.read_bytes() == b"helloworld\n" + TRUNCATED
    assert log.write(b"x") is False


def test_a_new_file_is_private_and_not_inherited(tmp_path: Path) -> None:
    path = tmp_path / "e.jsonl"
    log = CappedAppender.lines(path, 10)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert not os.get_inheritable(log._fd)
    log.close()


def test_a_refused_write_raises_and_ends_the_budget(tmp_path: Path) -> None:
    log = CappedAppender.lines(tmp_path / "a", 100)
    log.close()
    with pytest.raises(OSError):
        _ = log.write(b"x\n")
    assert log.truncated
    assert log.write(b"x\n") is False


def test_truncate_utf8_never_splits_a_character() -> None:
    assert truncate_utf8("short", 10) == "short"
    cut = truncate_utf8("ééééé", 5)
    assert cut == "éé\n" + TRUNCATED.decode()
    assert truncate_utf8("é", 1) == "\n" + TRUNCATED.decode()


@settings(derandomize=True, max_examples=200, deadline=None)
@given(text=st.text(max_size=60), cap=st.integers(0, 80))
def test_truncate_utf8_fits_the_cap_and_never_splits_a_character(text: str, cap: int) -> None:
    out = truncate_utf8(text, cap)
    if len(text.encode()) <= cap:
        assert out == text
    else:
        body = out.removesuffix("\n" + TRUNCATED.decode())
        assert len(body.encode()) <= cap
        assert text.startswith(body)
