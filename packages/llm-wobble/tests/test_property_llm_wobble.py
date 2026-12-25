from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st
from llm_wobble import is_double_escaped, strip_fenced_json

_ESCAPE_HEAVY = st.lists(st.sampled_from(["\\n", "\\t", "\\r", '\\"', "a", " "]), max_size=30).map("".join)


@given(before=_ESCAPE_HEAVY, after=_ESCAPE_HEAVY)
def test_a_real_line_break_anywhere_always_clears_it(before: str, after: str) -> None:
    assert is_double_escaped(f"{before}\n{after}") is False


@given(text=st.text(max_size=200))
def test_it_never_raises_and_always_answers(text: str) -> None:
    assert isinstance(is_double_escaped(text), bool)


@given(text=st.text(alphabet=st.characters(blacklist_characters="`"), max_size=200))
def test_text_with_no_fence_survives_stripping(text: str) -> None:
    assert strip_fenced_json(text) == text.strip()
