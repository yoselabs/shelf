"""The declared shape of `pyproject.toml`, the one place blueprint says what a value there may be.

Only the keys blueprint reads are named; every other key passes through. A reader takes the parsed document from `read` or `parse`
and may index what it names without a type check of its own: a wrong type was refused here, with the file and the dotted path.
"""

from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING

from blueprint.toml_shape import STR, Array, Map, Table, Union, check

if TYPE_CHECKING:
    from pathlib import Path

FILE = "pyproject.toml"

_ANY_TABLE = Table()

PYPROJECT = Table(
    {
        "project": Table(
            {
                "name": STR,
                "version": STR,
                "requires-python": STR,
                "dependencies": Array(STR),
                "optional-dependencies": Map(Array(STR)),
                "scripts": Map(STR),
            }
        ),
        "dependency-groups": Map(Array(Union((STR, _ANY_TABLE)))),
        "tool": Table(
            {
                "ruff": _ANY_TABLE,
                "pyrefly": _ANY_TABLE,
                "shelf-size": _ANY_TABLE,
                "blueprint": _ANY_TABLE,
                "uv": Table({"workspace": _ANY_TABLE}),
            }
        ),
    }
)


def parse(text: str, file: str = FILE) -> dict[str, object]:
    """The parsed document; `tomllib.TOMLDecodeError` for bad TOML, `TomlShapeError` for a wrong type."""
    return check(PYPROJECT, tomllib.loads(text), file)


def read(path: Path) -> dict[str, object]:
    return parse(path.read_text(encoding="utf-8"), path.name)
