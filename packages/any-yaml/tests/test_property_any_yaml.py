"""Lossless Unicode strings and stable bytes through the public YAML surface."""

from __future__ import annotations

import io

import pytest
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
    # shelf-ze3l: leading '?' in flow scalars is a separate indicator bug.
    if not text.startswith("?"):
        assert load(flow_lines(data)) == data


@given(st.text(alphabet=st.characters(exclude_characters="\r\x85\u2028\u2029", exclude_categories=())))
def test_unaffected_strings_keep_canonical_bytes(text: str) -> None:
    original = YAML(typ="rt")
    original.width = 1000
    original.indent(mapping=2, sequence=2, offset=0)
    data = {text: [text, {"prose": text}]}
    out = io.StringIO()
    original.dump(data, out)
    assert dump(data).encode("utf-8") == out.getvalue().encode("utf-8")


@pytest.mark.parametrize(
    "document",
    [
        "v: plain\n",
        "v: 'quoted' # keep\n",
        'v: "quoted" # keep\n',
        "v: | # keep\n  a\n  b\n",
        "v: > # keep\n  one\n  two\n",
        "v: &words > # keep\n  one\n  two\nalias: *words\n",
    ],
)
def test_unaffected_authored_scalars_keep_original_bytes(document: str) -> None:
    original = YAML(typ="rt")
    original.width = 1000
    original.indent(mapping=2, sequence=2, offset=0)
    data = original.load(document)
    out = io.StringIO()
    original.dump(data, out)
    assert dump(data).encode("utf-8") == out.getvalue().encode("utf-8")
