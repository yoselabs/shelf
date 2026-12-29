from __future__ import annotations

import io
import re
from typing import TYPE_CHECKING

import pytest
from any_yaml import YAMLError, append_item, dump, flow_lines, load
from hypothesis import example, given, settings
from hypothesis import strategies as st
from ruamel.yaml import YAML
from ruamel.yaml.scalarstring import (
    DoubleQuotedScalarString,
    FoldedScalarString,
    LiteralScalarString,
    PlainScalarString,
    SingleQuotedScalarString,
)

if TYPE_CHECKING:
    from collections.abc import Callable


def _main_block_end(lines: list[str], start: int) -> int:
    end = start + 1
    for index in range(start + 1, len(lines)):
        line = lines[index]
        if not line.strip():
            continue
        if line[0] not in " -#\t":
            break
        if line[0] != "#":
            end = index + 1
    return end


def _main_append(text: str, key: str, item: object) -> str:
    document = load(text) if text.strip() else dict[str, object]()
    if not isinstance(document, dict):
        message = "append_item: the document is not a mapping"
        raise TypeError(message)
    current = document.get(key)
    if current is not None and not isinstance(current, list):
        message = f"append_item: {key!r} is not a list"
        raise TypeError(message)
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    pattern = re.compile(rf"^(?:{re.escape(key)}|\"{re.escape(key)}\"|'{re.escape(key)}'):(?:\s|$)")
    at = next((i for i, line in enumerate(lines) if pattern.match(line)), None)
    if at is None:
        lines.append(f"{key}:\n")
        at = len(lines) - 1
    elif current is not None and not current:
        lines[at] = f"{key}:\n"
    end = _main_block_end(lines, at)
    found = next((m for m in map(re.compile(r"^( *)- ").match, lines[at + 1 : end]) if m), None)
    indent = found.group(1) if found else "  "
    block = [f"{indent}{line}\n" if line else "\n" for line in dump([item]).splitlines()]
    result = "".join(lines[:end] + block + lines[end:])
    try:
        extended = load(result) == {**document, key: [*(current or []), item]}
    except YAMLError:
        extended = False
    if not extended:
        message = f"append_item: {key!r} is not a block list this can extend"
        raise ValueError(message)
    return result


@pytest.mark.timeout(60)
@settings(deadline=None)
@given(
    key=st.text(alphabet=st.characters(exclude_characters="\r\x85\u2028\u2029", exclude_categories=())),
    source=st.sampled_from(["empty", "canonical", "nonempty", "authored", "alias", "shared"]),
    line_break=st.sampled_from(["\n", "\r", "\r\n"]),
)
@example(key=":foo", source="canonical", line_break="\n")
@example(key="items", source="alias", line_break="\n")
@example(key="items", source="shared", line_break="\n")
@example(key="x\ny", source="empty", line_break="\n")
@example(key="x" * 128, source="canonical", line_break="\r")
def test_unaffected_append_matches_main_bytes_and_failures(key: str, source: str, line_break: str) -> None:
    shared: list[str] = []
    documents = {
        "empty": "",
        "canonical": dump({key: []}),
        "nonempty": dump({key: ["old"]}),
        "authored": f"# authored\n{key}: []\n",
        "alias": f"a: &a []\n{key}: *a\n",
        "shared": dump({"a": shared, key: shared}),
    }
    text = documents[source].replace("\n", line_break)
    try:
        expected = _main_append(text, key, "next")
    except (TypeError, ValueError, YAMLError) as error:
        with pytest.raises(type(error)) as actual:
            append_item(text, key, "next")
        assert str(actual.value) == str(error)
    else:
        assert append_item(text, key, "next").encode("utf-8") == expected.encode("utf-8")


@pytest.mark.timeout(60)
@settings(deadline=None)
@given(st.text(alphabet=st.characters(exclude_categories=())))
@example("x\x85y")
@example("x\u2028y\u2029z\r\n")
@example("\ud800\udfff\ufffe\uffff")
@example("\ud800\u2028")
@example("?x")
@example(": x")
def test_all_unicode_strings_round_trip(text: str) -> None:
    assert load(dump(text)) == text
    data = {text: [text, {"prose": text}]}
    assert load(dump(data)) == data
    if not text.startswith(("?", ": ")):
        assert load(flow_lines(data)) == data


@pytest.mark.timeout(60)
@settings(deadline=None)
@given(st.text(alphabet=st.characters(exclude_characters="\r\x85\u2028\u2029", exclude_categories=())))
def test_unaffected_strings_keep_original_bytes(text: str) -> None:
    original = YAML(typ="rt")
    original.width = 1000
    original.indent(mapping=2, sequence=2, offset=0)
    data = {text: [text, {"prose": text}]}
    out = io.StringIO()
    original.dump(data, out)
    assert dump(data).encode("utf-8") == out.getvalue().encode("utf-8")
    original.width = 10**9
    out = io.StringIO()
    original.dump({text: 1}, out)
    assert flow_lines({text: 1}).encode("utf-8") == out.getvalue().encode("utf-8")


@pytest.mark.parametrize(
    ("length", "suffix"),
    [
        pytest.param(127, "", id="rest-064-0"),
        pytest.param(129, "", id="rest-064-2"),
        pytest.param(128, "\n", id="rest-064-5"),
        pytest.param(128, '"', id="rest-064-6"),
        pytest.param(128, "é", id="rest-064-8"),
    ],
)
def test_unaffected_flow_keys_keep_original_bytes(length: int, suffix: str) -> None:
    data = {"x" * length + suffix: 1}
    original = YAML(typ="rt")
    original.width = 10**9
    out = io.StringIO()
    original.dump(data, out)
    assert flow_lines(data).encode("utf-8") == out.getvalue().encode("utf-8")


@pytest.mark.timeout(60)
@settings(deadline=None)
@given(st.text(alphabet=st.characters(exclude_characters="\r\x85\u2028\u2029", exclude_categories=()), min_size=120, max_size=256))
@example("x" * 128)
@example("\t" * 512)
@example("\n" * 512)
def test_long_unaffected_flow_keys_keep_original_bytes(text: str) -> None:
    original = YAML(typ="rt")
    original.width = 10**9
    out = io.StringIO()
    original.dump({text: 1}, out)
    assert flow_lines({text: 1}).encode("utf-8") == out.getvalue().encode("utf-8")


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
    assert isinstance(data, dict)
    original.width = 10**9
    out = io.StringIO()
    for key in sorted(data):
        original.dump({key: data[key]}, out)
    assert flow_lines(data).encode("utf-8") == out.getvalue().encode("utf-8")


@pytest.mark.parametrize(
    ("string_type", "line_break", "surrogate"),
    [
        (str, "\x85", "\ud800"),
        (LiteralScalarString, "\r", "\udfff"),
        (FoldedScalarString, "\u2028", "\ud800"),
        (PlainScalarString, "\u2029", "\udfff"),
        (SingleQuotedScalarString, "\x85", "\ud800"),
        (DoubleQuotedScalarString, "\r", "\udfff"),
    ],
)
def test_surrogate_scalars_keep_original_output(string_type: Callable[[str], str], line_break: str, surrogate: str) -> None:
    original = YAML(typ="rt")
    original.width = 1000
    original.indent(mapping=2, sequence=2, offset=0)
    data = {"v": string_type(surrogate + line_break)}
    out = io.StringIO()
    original.dump(data, out)
    assert dump(data) == out.getvalue()
    if string_type in (LiteralScalarString, FoldedScalarString):
        with pytest.raises(UnicodeEncodeError):
            dump(data).encode("utf-8")
    key = string_type("x" * 128 + surrogate + line_break)
    original.width = 10**9
    out = io.StringIO()
    original.dump({key: 1}, out)
    assert flow_lines({key: 1}) == out.getvalue()
