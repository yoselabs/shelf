"""A reach map per test file (test file -> source files executed): recorded, loaded, and diffed to flag a widening."""

import contextlib
import io
import json
import warnings
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

import pytest

from test_reach.reach import Reach, _importable, run

FileMap = Mapping[str, frozenset[str]]


@dataclass(frozen=True)
class Growth:
    """A test file whose reach grew past the threshold: counts before and after, and the source files added."""

    test_file: str
    before: int
    after: int
    added: tuple[str, ...]


def to_file_map(reaches: Mapping[str, Reach]) -> dict[str, frozenset[str]]:
    """Union per-test reaches (`path::name`) into one entry per test file."""
    grouped: dict[str, frozenset[str]] = {}
    for node_id, item in reaches.items():
        name = node_id.split("::")[0]
        grouped[name] = grouped.get(name, frozenset()) | item.files
    return grouped


@dataclass(eq=False)
class _Collect:
    ids: list[str]

    def pytest_collection_modifyitems(self, items: list[pytest.Item]) -> None:
        self.ids.extend(item.nodeid for item in items)


def _collect(root: Path, test_files: list[str], import_roots: Iterable[str]) -> list[str]:
    collected: list[str] = []
    args = ["-q", "--collect-only", "-p", "no:cacheprovider", "-o", "addopts=", "--import-mode=importlib", "--rootdir", str(root)]
    with _importable(root, import_roots), contextlib.redirect_stdout(io.StringIO()), warnings.catch_warnings():
        warnings.resetwarnings()
        pytest.main([*args, *(str(root / name) for name in test_files)], plugins=[_Collect(collected)])
    return collected


def record(root: Path, test_files: Iterable[str], *, import_roots: Iterable[str] = ("src",)) -> dict[str, frozenset[str]]:
    """Measure every test of `test_files` (repo-relative paths) and return test file -> source files executed.

    A file that collects no tests, or does not exist, maps to the empty set, so it still shows up in the record.
    """
    names = sorted(set(test_files))
    root = root.resolve()
    ids = _collect(root, [name for name in names if (root / name).is_file()], import_roots)
    got = to_file_map(run(root, ids, import_roots=import_roots))
    return {name: got.get(name, frozenset()) for name in names}


def drift(old: FileMap, new: FileMap, *, threshold: int) -> list[Growth]:
    """Test files whose reach grew by more than `threshold` source files; a test file new to `old` starts from zero."""
    flagged = []
    for name in sorted(new):
        before = old.get(name, frozenset())
        added = tuple(sorted(new[name] - before))
        if len(added) > threshold:
            flagged.append(Growth(name, len(before), len(new[name]), added))
    return flagged


def save(path: Path, data: FileMap) -> None:
    """Write the map as sorted, indented JSON so a diff of two records is a diff of reach."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({name: sorted(data[name]) for name in sorted(data)}, indent=2) + "\n", encoding="utf-8")


def load(path: Path) -> dict[str, frozenset[str]]:
    return {name: frozenset(files) for name, files in json.loads(path.read_text(encoding="utf-8")).items()}
