from __future__ import annotations

from convert_md.fidelity import grade, grade_container
from hypothesis import given, settings
from hypothesis import strategies as st

_WHITESPACE_ONLY = st.text(alphabet=" \t\n\r", max_size=50)
_CLEAN_TEXT = st.text(alphabet=st.characters(categories=["L", "N"], max_codepoint=0x2FF), min_size=1, max_size=500)


@given(text=_WHITESPACE_ONLY)
@settings(max_examples=100)
def test_property_whitespace_only_output_is_always_failed(text: str) -> None:
    assert grade(markdown=text, source_size=100) == ("failed", ["all"], ["empty_output"])


@given(
    garbage_count=st.integers(min_value=1, max_value=50),
    clean_count=st.integers(min_value=0, max_value=50),
)
@settings(max_examples=100)
def test_property_garbage_density_above_threshold_is_always_partial(garbage_count: int, clean_count: int) -> None:
    markdown = ("\x01" * garbage_count) + ("a" * clean_count)
    density = garbage_count / len(markdown)
    if density > 0.02:
        verdict, lost, _warnings = grade_container(markdown=markdown, source_size=len(markdown) * 10)
        assert verdict == "partial"
        assert "encoding" in lost


@given(text=_CLEAN_TEXT)
@settings(max_examples=150)
def test_property_clean_short_text_always_grades_high(text: str) -> None:
    verdict, lost, warnings = grade_container(markdown=text, source_size=100)
    assert verdict == "high"
    assert lost == []
    assert warnings == []


def test_grade_container_skips_only_the_yield_check() -> None:
    markdown = "# Title\n\n" + "word " * 20
    assert grade(markdown=markdown, source_size=100_000)[1] == ["content"]
    assert grade_container(markdown=markdown, source_size=100_000) == ("high", [], [])
    assert grade_container(markdown=" ", source_size=5) == grade(markdown=" ", source_size=5)
