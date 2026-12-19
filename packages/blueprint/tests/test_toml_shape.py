"""One declared shape for the TOML blueprint reads: the walker, and `pyproject.toml`'s declaration held key by key."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint import init, pyproject_shape
from blueprint.config import SettingsConfig
from blueprint.toml_shape import BOOL, INT, STR, Anything, Array, Map, Shape, Table, TomlShapeError, Union, walk

if TYPE_CHECKING:
    from collections.abc import Iterator

    from blueprint.testing import Repo

_WRONG_SCALARS: tuple[object, ...] = (1, 1.5, True, "text", date(2026, 1, 1))


def _wrong_for(shape: Shape) -> Iterator[object]:
    """Values of every type the shape refuses, for its own position."""
    pool: tuple[object, ...] = (*_WRONG_SCALARS, [], {})
    for value in pool:
        try:
            walk(shape, value, "", "")
        except TomlShapeError:
            yield value


def _good(shape: Shape) -> object:
    match shape:
        case Array() | Anything():
            return []
        case Map() | Table():
            return {}
        case Union(options):
            return _good(options[0])
        case _:
            return {"s": "x", "i": 1, "b": True}[{str: "s", int: "i", bool: "b"}[shape.kind]]


def _cases(shape: Shape, path: str, wrap: object) -> Iterator[tuple[str, object]]:
    """(dotted path, whole document) for every wrong value at every declared position; `wrap(v)` nests v where `path` is."""
    for bad in _wrong_for(shape):
        yield path, wrap(bad)  # type: ignore[operator]
    match shape:
        case Table(fields):
            for key, sub in fields.items():
                at = f"{path}.{key}" if path else key
                yield from _cases(sub, at, lambda v, key=key: wrap({key: v}))  # type: ignore[operator]
        case Map(item):
            yield from _cases(item, f"{path}.k", lambda v: wrap({"k": v}))  # type: ignore[operator]
        case Array(item):
            yield from _cases(item, f"{path}[0]", lambda v: wrap([v]))  # type: ignore[operator]


_ALL = sorted(
    {(path, repr(doc)): (path, doc) for path, doc in _cases(pyproject_shape.PYPROJECT, "", lambda v: v) if path}.values(),
    key=lambda item: (item[0], repr(item[1])),
)


@pytest.mark.parametrize(("path", "document"), _ALL, ids=[f"{p}={d}" for p, d in _ALL])
def test_a_wrong_type_at_any_declared_key_is_refused_at_its_path(path: str, document: object) -> None:
    with pytest.raises(TomlShapeError) as refused:
        walk(pyproject_shape.PYPROJECT, document, "pyproject.toml", "")
    assert refused.value.path == path
    assert str(refused.value).startswith(f"pyproject.toml: {path} must be ")


def test_the_generated_cases_reach_every_declared_container_and_element() -> None:
    paths = {path for path, _ in _ALL}
    assert {
        "project",
        "project.dependencies",
        "project.dependencies[0]",
        "project.optional-dependencies.k[0]",
        "tool.uv.workspace",
    } <= paths


def test_an_absent_key_and_an_unknown_key_pass() -> None:
    assert pyproject_shape.parse("[tool.other]\nx = 1\n[project]\nfuture = [1]\n") == {
        "tool": {"other": {"x": 1}},
        "project": {"future": [1]},
    }


def test_a_bool_is_not_an_int_and_an_int_is_not_a_string() -> None:
    for shape, value in ((INT, True), (STR, 1), (BOOL, 1)):
        with pytest.raises(TomlShapeError, match="must be"):
            walk(shape, value, "f.toml", "k")


def test_a_union_names_every_option_it_refused() -> None:
    with pytest.raises(TomlShapeError, match="a string or a table, found an integer"):
        walk(Union((STR, Table())), 1, "f.toml", "k")


@pytest.mark.parametrize(
    ("text", "path"),
    [
        ("[tool]\nruff = []\n", "tool.ruff"),
        ("[tool]\npyrefly = 1\n", "tool.pyrefly"),
        ("[project]\ndependencies = 1\n", "project.dependencies"),
        ("[project]\noptional-dependencies = 1\n", "project.optional-dependencies"),
        ("[project.optional-dependencies]\nextra = 1\n", "project.optional-dependencies.extra"),
    ],
)
def test_the_known_malformed_spellings_are_refused_in_one_place(text: str, path: str) -> None:
    with pytest.raises(TomlShapeError) as refused:
        pyproject_shape.parse(text)
    assert refused.value.path == path


@pytest.mark.parametrize("tool", ["ruff = []", "pyrefly = 1", "uv = 1"])
def test_apply_refuses_a_malformed_pyproject_and_writes_nothing(repo: Repo, capsys: pytest.CaptureFixture[str], tool: str) -> None:
    text = f'[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n[tool]\n{tool}\n'
    repo.write("pyproject.toml", text)
    repo.write("uv.lock", "")
    assert init.write_plan(repo.root, repo.env, frozenset(), SettingsConfig(no_hooks=True)) == 2
    assert f"tool.{tool.split(' ', maxsplit=1)[0]} must be a table" in capsys.readouterr().err
    assert (repo.root / "pyproject.toml").read_text(encoding="utf-8") == text
