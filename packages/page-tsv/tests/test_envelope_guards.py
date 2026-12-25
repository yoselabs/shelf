from __future__ import annotations

import json

from page_tsv import Page, encode_envelope, encode_page_tsv, encode_page_tsv_dict
from pydantic import BaseModel


class Row(BaseModel):
    id: int
    title: str


def test_a_field_the_model_pruned_stays_pruned() -> None:
    payload = {"answer": "42"}
    out = json.loads(encode_envelope(payload, ("rows",)))

    assert out == {"answer": "42"}, "a pruned field was resurrected by the encoder"
    assert "rows" not in out
    assert "_rows_format" not in out


def test_a_present_but_empty_field_still_encodes() -> None:
    out = json.loads(encode_envelope({"rows": []}, ("rows",)))

    assert out["_rows_format"] == "tsv"
    assert out["rows"] == "\n"


def test_a_pre_encoded_tsv_string_is_not_blanked() -> None:
    pre_encoded = "id\ttitle\n1\tAlpha\n"
    out = json.loads(encode_envelope({"rows": pre_encoded}, ("rows",)))

    assert out["rows"] == pre_encoded, "populated pre-encoded content was overwritten"
    assert out["_rows_format"] == "tsv"


def test_one_untabulatable_field_does_not_void_the_whole_envelope() -> None:
    payload = {
        "headings": [[1, "Title"], [2, "Section"]],
        "rows": [{"id": 1, "title": "Alpha"}],
    }
    out = json.loads(encode_envelope(payload, ("headings", "rows")))

    assert out["headings"] == [[1, "Title"], [2, "Section"]], "untabulatable field should stay JSON"
    assert "_headings_format" not in out, "no discriminator for a field that did not become TSV"
    assert out["rows"] == "id\ttitle\n1\tAlpha\n", "a sibling field lost its encode"
    assert out["_rows_format"] == "tsv"


def test_columns_are_the_union_of_every_row_not_just_the_first() -> None:
    rows = [
        {"code": "quiet"},
        {"code": "loud", "severity": "critical"},
    ]
    out = json.loads(encode_envelope({"rows": rows}, ("rows",)))

    header, *lines = out["rows"].rstrip("\n").split("\n")
    assert header == "code\tseverity", f"severity was dropped from the header: {header!r}"
    assert lines == ["quiet\t", "loud\tcritical"], "a sparse row must widen, not shift"


def test_union_preserves_first_seen_order_across_rows() -> None:
    rows = [{"b": 1, "a": 2}, {"c": 3, "b": 4}]
    out = json.loads(encode_envelope({"rows": rows}, ("rows",)))

    assert out["rows"].split("\n")[0] == "b\ta\tc"


def test_the_page_dict_entrypoint_unions_its_columns_too() -> None:
    payload = {"items": [{"code": "quiet"}, {"code": "loud", "severity": "critical"}]}
    out = json.loads(encode_page_tsv_dict(payload))

    assert out["items"].split("\n")[0] == "code\tseverity"


def test_the_page_type_fallback_unions_its_columns_too() -> None:
    page: Page[dict[str, str]] = Page(items=[{"code": "quiet"}, {"code": "loud", "severity": "critical"}])
    out = json.loads(encode_page_tsv(page))

    assert out["items"].split("\n")[0] == "code\tseverity"


def test_the_typed_page_path_is_unchanged() -> None:
    out = json.loads(encode_page_tsv(Page[Row](items=[Row(id=1, title="Alpha")])))

    assert out["items"] == "id\ttitle\n1\tAlpha\n"
    assert out["_items_format"] == "tsv"


def test_model_rows_still_use_declared_field_order() -> None:
    out = json.loads(encode_envelope({"rows": [Row(id=1, title="Alpha").model_dump()]}, ("rows",)))

    assert out["rows"] == "id\ttitle\n1\tAlpha\n"
