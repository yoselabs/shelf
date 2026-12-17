"""The JSONC reader Biome and tsconfig share: comments and trailing commas go, strings stay whole."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.hidden_common import read_jsonc

if TYPE_CHECKING:
    from pathlib import Path

_CASES = {
    "line comment": ('{"a": 1, // note\n "b": 2}', {"a": 1, "b": 2}),
    "block comment": ('{"a": /* why */ 1}', {"a": 1}),
    "trailing comma": ('{"a": [1, 2,], }', {"a": [1, 2]}),
    "comment marks inside a string stay": (
        '{"url": "http://x//y", "g": "/* not a comment */"}',
        {"url": "http://x//y", "g": "/* not a comment */"},
    ),
    "escaped quote does not end the string": ('{"q": "a\\"//b"}', {"q": 'a"//b'}),
    "a block comment that never closes drops the rest": ('{"a": 1} /* never closes', {"a": 1}),
}


@pytest.mark.parametrize(("text", "expected"), _CASES.values(), ids=_CASES.keys())
def test_read_jsonc(tmp_path: Path, text: str, expected: dict[str, object]) -> None:
    path = tmp_path / "x.jsonc"
    path.write_text(text, encoding="utf-8")
    assert read_jsonc(path) == expected


def test_a_file_that_is_not_json_is_named_in_the_error(tmp_path: Path) -> None:
    path = tmp_path / "biome.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match=r"biome\.json does not parse"):
        read_jsonc(path)


def test_a_missing_file_reads_as_empty(tmp_path: Path) -> None:
    assert read_jsonc(tmp_path / "none.json") == {}
