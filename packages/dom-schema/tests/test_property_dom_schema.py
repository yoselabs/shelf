from __future__ import annotations

from dom_schema import Field, Schema, Yield, extract
from hypothesis import given, settings
from hypothesis import strategies as st

_SAFE_TEXT = st.text(alphabet=st.characters(categories=["L", "N"], max_codepoint=0x2FF), min_size=1, max_size=20)

_SCHEMA = Schema(
    container="div.list",
    row="div.item",
    fields={"title": Field(css=".title")},
)


@given(row_texts=st.lists(_SAFE_TEXT, min_size=1, max_size=15))
@settings(max_examples=100)
def test_property_container_with_n_matching_rows_yields_ok_with_n_rows(row_texts: list[str]) -> None:
    items = "".join(f'<div class="item"><span class="title">{t}</span></div>' for t in row_texts)
    html = f'<div class="list">{items}</div>'
    result = extract(html, _SCHEMA)
    assert result.verdict is Yield.OK
    assert len(result.rows) == len(row_texts)
    assert bool(result) is True
    assert result.is_rot is False
    assert [r["title"] for r in result.rows] == row_texts


@given(html=st.text(alphabet=st.characters(categories=["L", "N"]), max_size=100))
@settings(max_examples=100)
def test_property_container_never_present_is_always_rot(html: str) -> None:
    result = extract(html, _SCHEMA)
    assert result.verdict is Yield.ROT
    assert bool(result) is False
    assert result.is_rot is True
    assert result.rows == ()


@given(filler=_SAFE_TEXT)
@settings(max_examples=50)
def test_property_container_present_with_zero_rows_is_empty_not_rot(filler: str) -> None:
    html = f'<div class="list"><p>{filler}</p></div>'
    result = extract(html, _SCHEMA)
    assert result.verdict is Yield.EMPTY
    assert bool(result) is False
    assert result.is_rot is False
    assert result.rows == ()


@given(n_missing=st.integers(min_value=1, max_value=10), n_present=st.integers(min_value=0, max_value=10))
@settings(max_examples=100)
def test_property_rows_missing_every_required_field_count_toward_rot_not_ok(n_missing: int, n_present: int) -> None:
    schema = Schema(container="div.list", row="div.item", fields={"title": Field(css=".title", required=True)})
    missing_items = "".join('<div class="item"><span class="other">x</span></div>' for _ in range(n_missing))
    present_items = "".join(f'<div class="item"><span class="title">t{i}</span></div>' for i in range(n_present))
    html = f'<div class="list">{missing_items}{present_items}</div>'
    result = extract(html, schema)
    if n_present == 0:
        assert result.verdict is Yield.ROT
        assert result.missing.get("title") == n_missing
    else:
        assert result.verdict is Yield.OK
        assert len(result.rows) == n_present
        assert result.missing.get("title") == n_missing
