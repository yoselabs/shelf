"""Lossless Unicode strings and stable bytes through the public YAML surface."""

from __future__ import annotations

import io

from any_yaml import dump, flow_lines, load
from hypothesis import example, given
from hypothesis import strategies as st
from ruamel.yaml import YAML


@given(st.text(alphabet=st.characters(exclude_categories=())))
@example("x\x85y")
@example("x\u2028y\u2029z\r\n")
@example("\ud800\udfff\ufffe\uffff")
def test_all_unicode_strings_round_trip(text: str) -> None:
    assert load(dump(text)) == text
    data = {text: [text, {"prose": text}]}
    assert load(dump(data)) == data
    assert load(flow_lines(data)) == data


@given(st.text(alphabet=st.characters(exclude_characters="\n\r\x85\u2028\u2029", exclude_categories=())))
def test_strings_without_yaml_line_breaks_keep_canonical_bytes(text: str) -> None:
    original = YAML(typ="rt")
    original.width = 1000
    original.indent(mapping=2, sequence=2, offset=0)
    data = {text: [text, {"prose": text}]}
    out = io.StringIO()
    original.dump(data, out)
    assert dump(data).encode("utf-8") == out.getvalue().encode("utf-8")
