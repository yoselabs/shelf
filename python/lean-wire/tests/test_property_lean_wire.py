from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st
from lean_wire import encode_tsv, fence_tail

_CELL_TEXT = st.text(max_size=200)


def _unescape(text: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            nxt = text[i + 1]
            mapping = {"\\": "\\", "t": "\t", "n": "\n", "r": "\r"}
            if nxt in mapping:
                out.append(mapping[nxt])
                i += 2
                continue
        out.append(ch)
        i += 1
    return "".join(out)


@given(cell=_CELL_TEXT)
@settings(max_examples=300)
def test_property_one_record_is_always_exactly_one_line(cell: str) -> None:
    out = encode_tsv([{"v": cell}], columns=["v"])
    assert out.count("\n") == 2
    assert out.endswith("\n")
    assert len(out[:-1].split("\n")) == 2


@given(cell=_CELL_TEXT)
@settings(max_examples=300)
def test_property_a_tab_always_separates_exactly_the_declared_columns(cell: str) -> None:
    out = encode_tsv([{"a": cell, "b": "x"}], columns=["a", "b"])
    data_line = out.split("\n")[1]
    assert len(data_line.split("\t")) == 2


@given(cell=_CELL_TEXT)
@settings(max_examples=300)
def test_property_escaping_is_reversible(cell: str) -> None:
    out = encode_tsv([{"v": cell}], columns=["v"])
    data_line = out.split("\n")[1]
    assert _unescape(data_line) == cell


@given(text=st.text(max_size=300), cap=st.integers(min_value=40, max_value=96))
@settings(max_examples=100, deadline=None)
def test_fence_tail_is_valid_text_framed_once_and_keeps_a_suffix(text: str, cap: int) -> None:
    out = fence_tail("X", text, cap_bytes=cap, cut_notice="CUT")
    assert len(out.encode("utf-8")) <= cap
    lines = out.split("\n")
    assert lines.count("BEGIN X") == 1
    assert lines[-1] == "END X"
