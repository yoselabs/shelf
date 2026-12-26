from __future__ import annotations

import pytest
from any_file import slugify
from hypothesis import given, settings
from hypothesis import strategies as st


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("MCP spec v2", "mcp-spec-v2"),
        ("  hello  world  ", "hello-world"),
        ("C++ & Rust", "c-rust"),
        ("2026-09-13 notes", "2026-09-13-notes"),
        ("v1.2 spec", "v1-2-spec"),
        ("Already-A-Slug", "already-a-slug"),
    ],
)
def test_ascii_text_slugs_the_way_it_always_did(text: str, expected: str) -> None:
    assert slugify(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Проект", "proekt"),
        ("報告書", "baogaoshu"),
        ("Café Münster", "cafe-munster"),
        ("naïve—dash", "naive-dash"),
        ("Ünicode ✨ emoji", "unicode-sparkles-emoji"),
    ],
)
def test_a_non_latin_title_slugs_to_its_transliteration(text: str, expected: str) -> None:
    assert slugify(text) == expected


@pytest.mark.parametrize("text", ["", "!!!", "   ", "---"])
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
