from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st
from managed_region import replace_region

S = "<<S>>"
E = "<<E>>"

_SAFE_TEXT = st.text(max_size=200).filter(lambda t: S not in t and E not in t)


@given(body=_SAFE_TEXT, content=_SAFE_TEXT)
@settings(max_examples=200)
def test_property_idempotent_for_any_body_and_content(body: str, content: str) -> None:
    once = replace_region(body, content, start_marker=S, end_marker=E)
    twice = replace_region(once, content, start_marker=S, end_marker=E)
    assert once == twice


@given(body=_SAFE_TEXT, content=_SAFE_TEXT)
@settings(max_examples=200)
def test_property_always_exactly_one_marker_pair(body: str, content: str) -> None:
    out = replace_region(body, content, start_marker=S, end_marker=E)
    assert out.count(S) == 1
    assert out.count(E) == 1


@given(prose=_SAFE_TEXT, content1=_SAFE_TEXT, content2=_SAFE_TEXT)
@settings(max_examples=200)
def test_property_prose_before_region_survives_a_replace(prose: str, content1: str, content2: str) -> None:
    if prose.strip() == "":
        return
    first = replace_region(prose, content1, start_marker=S, end_marker=E)
    second = replace_region(first, content2, start_marker=S, end_marker=E)
    assert prose.rstrip("\n") in second
    assert second.index(prose.rstrip("\n")) < second.index(S)


@given(content=st.text(max_size=100))
@settings(max_examples=200)
def test_property_escaped_content_never_creates_a_second_pair(content: str) -> None:

    def escape(text: str) -> str:
        return text.replace(S, "<<S_>>").replace(E, "<<E_>>")

    out = replace_region("prose\n", content, start_marker=S, end_marker=E, escape=escape)
    assert out.count(S) == 1
    assert out.count(E) == 1
