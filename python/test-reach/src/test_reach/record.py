from __future__ import annotations

import contextlib
import io
import json
import warnings
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest

from test_reach.reach import Reach, _importable, run

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

FileMap = Mapping[str, frozenset[str]]


@dataclass(frozen=True)
class Growth:
    test_file: str
    before: int
    after: int
    added: tuple[str, ...]


def to_file_map(reaches: Mapping[str, Reach]) -> dict[str, frozenset[str]]:
    grouped: dict[str, frozenset[str]] = {}
    for node_id, item in reaches.items():
        name = node_id.split("::")[0]
        grouped[name] = grouped.get(name, frozenset()) | item.files
    return grouped


@dataclass(eq=False)
class _Collect:
    ids: list[str]
    exit_code: int = 0
    output: str = ""

    def pytest_collection_modifyitems(self, items: list[pytest.Item]) -> None:
        self.ids.extend(item.nodeid for item in items)


def _collect(root: Path, test_files: list[str], import_roots: Iterable[str]) -> _Collect:
    collected = _Collect([])
    args = ["-q", "--collect-only", "-p", "no:cacheprovider", "-o", "addopts=", "--import-mode=importlib", "--rootdir", str(root)]
    output = io.StringIO()
    with _importable(root, import_roots), contextlib.redirect_stdout(output), warnings.catch_warnings():
        warnings.resetwarnings()
        collected.exit_code = pytest.main([*args, *(str(root / name) for name in test_files)], plugins=[collected])
    collected.output = output.getvalue()
    return collected


def record(root: Path, test_files: Iterable[str], *, import_roots: Iterable[str] = ("src",)) -> dict[str, frozenset[str]]:
    names = sorted(set(test_files))
    root = root.resolve()
    collected = _collect(root, [name for name in names if (root / name).is_file()], import_roots)
    got = to_file_map(run(root, collected.ids, import_roots=import_roots))
    return {name: got.get(name, frozenset()) for name in names}


def drift(old: FileMap, new: FileMap, *, threshold: int) -> list[Growth]:
    flagged = []
    for name in sorted(new):
        before = old.get(name, frozenset())
        added = tuple(sorted(new[name] - before))
        if len(added) > threshold:
            flagged.append(Growth(name, len(before), len(new[name]), added))
    return flagged


def save(path: Path, data: FileMap) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({name: sorted(data[name]) for name in sorted(data)}, indent=2) + "\n", encoding="utf-8")


def load(path: Path) -> dict[str, frozenset[str]]:
    return {name: frozenset(files) for name, files in json.loads(path.read_text(encoding="utf-8")).items()}
