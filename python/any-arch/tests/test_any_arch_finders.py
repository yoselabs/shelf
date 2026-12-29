from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from any_arch import Rule, check, plant, rows
from any_arch.finders import calls_of, enum_value_access, imports_of, repeated_literals
from any_arch.rule import findings

if TYPE_CHECKING:
    from pathlib import Path

    from any_arch import Row

MOD = "packages/pkg/src/pkg/mod.py"
VOCABULARY = "from enum import StrEnum as Vocabulary\nclass Word(Vocabulary):\n    YES = 'yes'\n"
FIELDS = "class Setting[T]:\n    value: T\nclass Settings:\n    chosen: Setting[str]\ndef settings() -> Settings:\n    return Settings()\n"


def _strings(table: dict[str, Row]) -> Rule:
    return Rule("repeated-string", "name the string once", repeated_literals(), table, kinds=("debt", "outcome"))


def _enums(table: dict[str, Row], codecs: tuple[str, ...] = ()) -> Rule:
    return Rule("enum-value", "keep .value in codecs", enum_value_access(codecs=codecs), table)


def _tree(root: Path, files: dict[str, str]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers=["packages/*"]\n')
    for name, text in files.items():
        path = root / "packages/pkg/src/pkg" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    (root / "packages/pkg/pyproject.toml").write_text('[project]\nname="pkg"\n')


def _enum_keys(root: Path, files: dict[str, str], codecs: tuple[str, ...] = ()) -> dict[str, list[int]]:
    _tree(root, files)
    return findings(_enums({}, codecs), root)


@pytest.mark.parametrize(
    "value",
    [
        pytest.param("", id="rest-369-1"),
    ],
)
def test_three_literals_are_a_hit_but_a_shared_constant_is_not(tmp_path: Path, value: str) -> None:
    repeated = f"a = {value!r}\nb = {value!r}\ndef read():\n    return {value!r}"
    assert plant(_strings({}), tmp_path, repeated) == {f"{MOD}::{value!r}": [1, 2, 4]}
    shared = f"TEXT = {value!r}\na = TEXT\nb = TEXT\ndef read():\n    return TEXT"
    assert plant(_strings({}), tmp_path, shared) == {}


def test_docstrings_comments_bytes_and_fstring_text_are_not_counted(tmp_path: Path) -> None:
    source = """
"same"
class Reader:
    "same"
    def read(self):
        "same"
async def read():
    "same"
# 'same' 'same' 'same'
raw = [b'same', b'same', b'same']
text = [f'same{1}', f'same{2}', f'same{3}']
formatted = [f'{1:same}', f'{2:same}', f'{3:same}']
"""
    assert plant(_strings({}), tmp_path, source) == {}


@pytest.mark.parametrize(
    "source",
    [
        "items = [f\"{'same'}\", f\"{'same'}\", f\"{'same'}\"]",
        "items = ['sa' 'me', 's\\x61me', \"same\"]",
        "def first():\n    return 'same'\ndef second():\n    return 'same'\nclass Reader:\n    text = 'same'",
        "value = 1\n'same'\n'same'\n'same'",
    ],
)
def test_executable_literals_count_by_decoded_value_across_the_module(tmp_path: Path, source: str) -> None:
    assert len(plant(_strings({}), tmp_path, source)[f"{MOD}::'same'"]) == 3


def test_two_spellings_per_module_pass(tmp_path: Path) -> None:
    assert plant(_strings({}), tmp_path, "a = 'same'\nb = 'same'") == {}


def test_a_repeated_literal_row_is_an_exact_count_that_only_shrinks(tmp_path: Path) -> None:
    key = f"{MOD}::'same'"
    rule = _strings(rows("outcome: kept", (key, 3)))
    plant(rule, tmp_path, "a = ['same', 'same', 'same', 'same']")
    with pytest.raises(AssertionError, match="over"):
        check(rule, tmp_path)
    plant(rule, tmp_path, "a = ['same', 'same', 'same']")
    check(rule, tmp_path)
    plant(rule, tmp_path, "a = ['same', 'same']")
    with pytest.raises(AssertionError, match="stale"):
        check(rule, tmp_path)


@pytest.mark.parametrize(
    "consumer",
    [
        "text = Word.YES.value",
        "def render(word: Word):\n    return word.value",
        "def render():\n    word = Word.YES\n    return word.value",
        "class Words:\n    word: Word\n    def render(self):\n        return self.word.value",
        "async def render(word: 'Word'):\n    return word.value",
        "def render(word=Word.YES.value):\n    pass",
        "class Child(Word):\n    pass\ntext = Child.YES.value",
    ],
)
def test_enum_value_access_is_a_hit(tmp_path: Path, consumer: str) -> None:
    assert _enum_keys(tmp_path, {"words.py": VOCABULARY + consumer})


def test_the_key_names_the_file_symbol_receiver_and_occurrence_not_the_line(tmp_path: Path) -> None:
    source = VOCABULARY + "def render(word: Word):\n    return word.value, word.value"
    keys = _enum_keys(tmp_path, {"words.py": source})
    assert set(keys) == {"packages/pkg/src/pkg/words.py|render|word|1", "packages/pkg/src/pkg/words.py|render|word|2"}
    moved = _enum_keys(tmp_path, {"words.py": "\n\n" + source})
    assert set(moved) == set(keys)
    assert moved != keys


@pytest.mark.parametrize(
    "codecs",
    [
        pytest.param(("*/words.py",), id="rest-450-0"),
    ],
)
def test_a_codec_module_may_spell_the_value(tmp_path: Path, codecs: tuple[str, ...]) -> None:
    assert _enum_keys(tmp_path, {"words.py": VOCABULARY + "text = Word.YES.value"}, codecs) == {}


def test_a_module_that_is_not_a_codec_may_not(tmp_path: Path) -> None:
    assert _enum_keys(tmp_path, {"other.py": VOCABULARY + "text = Word.YES.value"}, ("*/words.py",))


def test_imported_annotations_fields_returns_and_assignments_tell_non_enums_apart(tmp_path: Path) -> None:
    use = """from pkg.fields import Setting as Field, Settings, settings as load
import pkg.fields as fields
def render(config: 'Settings', field: Field[str]):
    alias = config.chosen
    created = fields.Setting()
    return field.value, alias.value, created.value, load().chosen.value
"""
    assert _enum_keys(tmp_path, {"fields.py": FIELDS, "feature/use.py": use}) == {}


def test_a_class_field_does_not_mask_a_global_enum_in_a_method(tmp_path: Path) -> None:
    source = (
        VOCABULARY
        + FIELDS
        + "field = Word.YES\nclass Consumer:\n    field: Setting[str]\n    def render(self):\n        return field.value\n"
    )
    assert _enum_keys(tmp_path, {"words.py": source})


@pytest.mark.parametrize(
    "consumer",
    [
        "def render(unknown):\n    return unknown.value",
        "def render(field: Setting[str]):\n    field = fetch()\n    return field.value",
        "def render(field: Setting[str]):\n    return (lambda field: field.value)(fetch())",
        "def render(field: Setting[str]):\n    return [field.value for field in fetch()]",
        "def render(field: Setting[str]):\n    from vendor import field\n    return field.value",
        "def render(field: Setting[str]):\n    try:\n        work()\n    except Exception as field:\n        return field.value",
        "def render(field: Setting[str]):\n    match fetch():\n        case field:\n            return field.value",
        "class Consumer:\n    field = fetch()\n    text = field.value",
    ],
)
def test_unknown_or_shadowed_receivers_fail_closed(tmp_path: Path, consumer: str) -> None:
    assert _enum_keys(tmp_path, {"fields.py": FIELDS + consumer})


def test_an_enum_in_another_file_is_resolved_across_the_scan(tmp_path: Path) -> None:
    files = {"words.py": VOCABULARY, "use.py": "from pkg.words import Word\ntext = Word.YES.value"}
    assert set(_enum_keys(tmp_path, files)) == {"packages/pkg/src/pkg/use.py|<module>|Word.YES|1"}


def test_imports_of_matches_the_module_and_its_submodules_but_not_a_prefix(tmp_path: Path) -> None:
    rule = Rule("imports", "fix", imports_of("sqlite3", "pydantic"), {})
    source = "import sqlite3\nimport sqlite3x\nfrom pydantic.v1 import X\nfrom . import sqlite3\nimport os\n"
    assert plant(rule, tmp_path, source) == {MOD: [1, 3]}


def test_calls_of_matches_the_dotted_callee(tmp_path: Path) -> None:
    rule = Rule("calls", "fix", calls_of("os.killpg", "signal.signal"), {})
    assert plant(rule, tmp_path, "import os, signal\nos.killpg(1, 2)\nsignal.signal(1, h)\nkill(1)\n") == {MOD: [2, 3]}
