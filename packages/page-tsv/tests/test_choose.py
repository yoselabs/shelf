"""choose_format: flag, then env, then terminal and shape."""

from __future__ import annotations

import json

import pytest
from page_tsv import OutputFormat, choose_format, encode_document, encode_fields, parse_format


def test_terminal_gets_text_whatever_the_shape() -> None:
    assert choose_format(flag=None, env=None, tty=True, tabular=True) is OutputFormat.TEXT
    assert choose_format(flag=None, env="", tty=True, tabular=False) is OutputFormat.TEXT


def test_capture_gets_tsv_for_a_table_and_json_for_nested() -> None:
    assert choose_format(flag=None, env=None, tty=False, tabular=True) is OutputFormat.TSV
    assert choose_format(flag=None, env=None, tty=False, tabular=False) is OutputFormat.JSON


def test_env_overrides_detection_and_flag_overrides_env() -> None:
    assert choose_format(flag=None, env="json", tty=True, tabular=True) is OutputFormat.JSON
    assert choose_format(flag="tsv", env="json", tty=True, tabular=False) is OutputFormat.TSV


def test_flag_wins_even_over_an_invalid_env() -> None:
    assert choose_format(flag="text", env="yaml", tty=False, tabular=True) is OutputFormat.TEXT


def test_invalid_env_without_a_flag_raises() -> None:
    with pytest.raises(ValueError, match=r"yaml.*accepted: text, json, tsv"):
        choose_format(flag=None, env="yaml", tty=False, tabular=True)


def test_invalid_flag_raises() -> None:
    with pytest.raises(ValueError, match="unknown output format"):
        parse_format("yaml")


def test_document_is_one_json_line_with_unicode_kept() -> None:
    out = encode_document({"b": "é\n", "a": 1})
    assert out.endswith("\n")
    assert out.count("\n") == 1
    assert json.loads(out) == {"a": 1, "b": "é\n"}


def test_fields_view_is_a_field_value_table_with_nested_json() -> None:
    assert encode_fields({"id": 1, "tags": ["x"]}) == 'field\tvalue\nid\t1\ntags\t["x"]\n'
