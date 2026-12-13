"""Plain YAML values and structural refusal paths through the public API."""

from __future__ import annotations

from datetime import date

import any_yaml
import pytest


@pytest.mark.parametrize("text", ["", "null", "true", "42", "1.5", "word", "[]", "{}"])
def test_load_plain_accepts_each_root_shape(text: str) -> None:
    value: any_yaml.PlainValue = any_yaml.load_plain(text)
    assert value == any_yaml.load(text)


def test_load_plain_returns_fresh_nested_plain_values() -> None:
    text = "on: yes\nentries: [{options: {patch: [null, true, 42, 1.5, café]}}]\n"
    first = any_yaml.load_plain(text)
    assert first == {"on": "yes", "entries": [{"options": {"patch": [None, True, 42, 1.5, "café"]}}]}
    assert isinstance(first, dict)
    first["entries"] = []
    assert any_yaml.load_plain(text) == any_yaml.load(text)


@pytest.mark.parametrize(
    ("patch", "suffix", "reason"),
    [
        ("{1: value}", "[1]", "non-text key"),
        ("{true: value}", "[True]", "non-text key"),
        ("{null: value}", "[None]", "non-text key"),
        ("&loop [*loop]", "[0]", "recursive alias"),
        ("&loop {child: *loop}", ".child", "recursive alias"),
        ("&loop [{child: *loop}]", "[0].child", "recursive alias"),
        ("2026-12-13", "", "date"),
        ("2026-12-13T12:00:00Z", "", "datetime"),
        ("!!binary YWJj", "", "bytes"),
        ("!!set {a: null}", "", "set"),
    ],
)
def test_load_plain_refuses_with_nested_path(patch: str, suffix: str, reason: str) -> None:
    text = f"entries: [null, null, null, {{options: {{patch: {patch}}}}}]\n"
    path = f"entries[3].options.patch{suffix}"
    with pytest.raises(any_yaml.PlainValueError) as caught:
        any_yaml.load_plain(text)
    assert caught.value.path == path
    assert path in str(caught.value)
    assert reason in str(caught.value)
    assert isinstance(caught.value, any_yaml.YAMLError)


@pytest.mark.parametrize(
    ("text", "path"),
    [("2026-12-13", "$"), ("&loop [*loop]", "$[0]"), ('{"a.b": {"space key": !!binary YQ==}}', "['a.b']['space key']")],
)
def test_load_plain_paths_identify_roots_and_unusual_keys(text: str, path: str) -> None:
    with pytest.raises(any_yaml.PlainValueError) as caught:
        any_yaml.load_plain(text)
    assert caught.value.path == path


def test_load_plain_allows_shared_nonrecursive_aliases() -> None:
    text = "first: &shared {values: [1, 2]}\nsecond: *shared\n"
    assert any_yaml.load_plain(text) == {"first": {"values": [1, 2]}, "second": {"values": [1, 2]}}


def test_load_plain_malformed_raises_yamlerror() -> None:
    with pytest.raises(any_yaml.YAMLError):
        any_yaml.load_plain("a: [broken")


def test_existing_readers_keep_permissive_scalar_and_key_contracts() -> None:
    text = "1: 2026-12-13\n"
    assert any_yaml.load(text) == {1: date(2026, 12, 13)}
    assert any_yaml.read(text) == {1: date(2026, 12, 13)}
