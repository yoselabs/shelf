from __future__ import annotations

import pytest
from any_file import slugify
from hypothesis import given, settings
from hypothesis import strategies as st


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("MCP spec v2", "mcp-spec-v2", id="rest-160-0"),
        pytest.param("  hello  world  ", "hello-world", id="rest-160-1"),
        pytest.param("C++ & Rust", "c-rust", id="rest-160-2"),
    ],
)
def test_ascii_text_slugs_the_way_it_always_did(text: str, expected: str) -> None:
    assert slugify(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("Проект", "proekt", id="rest-217-0"),
        pytest.param("報告書", "baogaoshu", id="rest-217-1"),
        pytest.param("Ünicode ✨ emoji", "unicode-sparkles-emoji", id="rest-217-4"),
    ],
)
def test_a_non_latin_title_slugs_to_its_transliteration(text: str, expected: str) -> None:
    assert slugify(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("", id="rest-283-0"),
        pytest.param("!!!", id="rest-283-1"),
    ],
)
def test_text_that_survives_as_nothing_takes_the_fallback(text: str) -> None:
    assert slugify(text) == "untitled"
    assert slugify(text, fallback="file") == "file"


def test_the_cap_bounds_the_result_not_the_input() -> None:
    assert slugify("a" * 100) == "a" * 48
    assert slugify("a" * 100, max_length=60) == "a" * 60


def test_a_cut_landing_mid_word_leaves_no_trailing_hyphen() -> None:
    slug = slugify("aaaa bbbb cccc dddd eeee ffff gggg hhhh iiii jjjj", max_length=15)

    assert not slug.endswith("-")
    assert slug == "aaaa-bbbb-cccc"


def test_an_empty_fallback_is_honoured() -> None:
    assert slugify("!!!", fallback="") == ""


def test_the_fallback_is_cut_to_max_length() -> None:
    assert slugify("", max_length=1) == "u"


@settings(derandomize=True, max_examples=200)
@given(st.text(), st.integers(min_value=1, max_value=64))
def test_slugify_is_bounded_and_idempotent_for_every_max_length(text: str, n: int) -> None:
    once = slugify(text, max_length=n)
    assert len(once) <= n
    assert slugify(once, max_length=n) == once
