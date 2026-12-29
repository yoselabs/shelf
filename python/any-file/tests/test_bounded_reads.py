from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest
from any_file import Head, Tail, read_head, read_tail

if TYPE_CHECKING:
    from pathlib import Path


def test_head_of_a_short_file_is_whole_and_not_more(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("hello\n")
    assert read_head(tmp_path / "a.txt", 100) == Head("hello\n", more=False)


def test_head_stops_at_the_cap_and_says_more(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("abcdef")
    assert read_head(tmp_path / "a.txt", 4) == Head("abcd", more=True)
    assert read_head(tmp_path / "a.txt", 6) == Head("abcdef", more=False)


def test_head_drops_a_character_cut_by_the_cap(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("aé")
    assert read_head(tmp_path / "a.txt", 2) == Head("a", more=True)


def test_unreadable_things_raise_and_nothing_is_created(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        read_head(tmp_path / "missing", 10)
    with pytest.raises(FileNotFoundError):
        read_tail(tmp_path / "missing", 10)
    with pytest.raises(OSError):
        read_head(tmp_path, 10)
    assert not (tmp_path / "missing").exists()


def test_a_fifo_is_never_read(tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "pipe")
    with pytest.raises(OSError):
        read_head(tmp_path / "pipe", 10)
    with pytest.raises(OSError):
        read_tail(tmp_path / "pipe", 10)


def test_tail_of_a_short_file_is_whole(tmp_path: Path) -> None:
    (tmp_path / "a.log").write_text("one\ntwo\n")
    assert read_tail(tmp_path / "a.log", 100) == Tail("one\ntwo\n", cut=False)


def test_tail_drops_the_cut_first_line(tmp_path: Path) -> None:
    (tmp_path / "a.log").write_text("alpha\nbeta\ngamma\n")
    assert read_tail(tmp_path / "a.log", 13) == Tail("beta\ngamma\n", cut=True)
    assert read_tail(tmp_path / "a.log", 11) == Tail("beta\ngamma\n", cut=True)


def test_tail_keeps_a_first_line_the_cap_starts_exactly_on(tmp_path: Path) -> None:
    (tmp_path / "a.log").write_text("alpha\nbeta\n")
    assert read_tail(tmp_path / "a.log", 5) == Tail("beta\n", cut=True)
    assert read_tail(tmp_path / "a.log", 5 + 6) == Tail("alpha\nbeta\n", cut=False)


def test_one_line_longer_than_the_cap_is_empty_and_cut(tmp_path: Path) -> None:
    (tmp_path / "a.log").write_text("x" * 50)
    assert read_tail(tmp_path / "a.log", 10) == Tail("", cut=True)


def test_tail_lines_keeps_the_last_n_and_marks_the_cut(tmp_path: Path) -> None:
    (tmp_path / "a.log").write_text("1\n2\n3\n4\n")
    assert read_tail(tmp_path / "a.log", 100, lines=2) == Tail("3\n4\n", cut=True)
    assert read_tail(tmp_path / "a.log", 100, lines=4) == Tail("1\n2\n3\n4\n", cut=False)
    assert read_tail(tmp_path / "a.log", 100, lines=0) == Tail("", cut=True)


def test_invalid_bytes_decode_with_replacement(tmp_path: Path) -> None:
    (tmp_path / "a.log").write_bytes(b"ok \xff\n")
    assert read_tail(tmp_path / "a.log", 100) == Tail("ok �\n", cut=False)


@pytest.mark.parametrize(
    "cap",
    [
        pytest.param(1, id="rest-284-0"),
        pytest.param(7, id="rest-284-2"),
        pytest.param(12, id="rest-284-3"),
    ],
)
def test_tail_never_returns_more_than_a_suffix_of_the_file(tmp_path: Path, cap: int) -> None:
    body = "aa\nbbb\ncccc\nd\n"
    (tmp_path / "a.log").write_text(body)
    tail = read_tail(tmp_path / "a.log", cap)
    assert body.endswith(tail.text)
    assert len(tail.text) <= cap
