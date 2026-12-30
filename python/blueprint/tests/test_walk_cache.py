from __future__ import annotations

import os
from typing import TYPE_CHECKING

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from blueprint import model

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    import pytest

_TREE = {
    "a.py": "",
    "src/b.py": "",
    "src/pkg/c.py": "",
    "src/pkg/deep/d.py": "",
    "docs/e.md": "",
    "docs/gen/f.py": "",
    "node_modules/x/g.py": "",
    ".git/h.py": "",
    "Unity/ProjectSettings/p.asset": "",
    "Unity/Library/lib.py": "",
}


def _make(root: Path) -> None:
    for rel, text in _TREE.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


@settings(max_examples=60, suppress_health_check=[HealthCheck.function_scoped_fixture], deadline=None)
@given(
    pattern=st.sampled_from(["*.py", "*.md", "*", "c.py", "*.asset"]),
    max_depth=st.one_of(st.none(), st.integers(min_value=0, max_value=5)),
    skip=st.lists(st.sampled_from(["docs", "docs/gen", "src/pkg", "src/*", "a.py", "nothing"]), max_size=3).map(tuple),
)
def test_a_cached_walk_equals_an_uncached_one(
    tmp_path_factory: pytest.TempPathFactory, pattern: str, max_depth: int | None, skip: tuple[str, ...]
) -> None:
    root = tmp_path_factory.mktemp("tree")
    _make(root)
    plain = model.walk(root, pattern, max_depth, skip)
    with model.walk_cache():
        assert model.walk(root, pattern, max_depth, skip) == plain
        assert model.walk(root, pattern, max_depth, skip) == plain


def test_a_tree_is_listed_once_inside_the_cache_and_every_time_outside(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _make(tmp_path)
    scans = 0
    real = os.walk

    def counting(top: Path) -> Iterator[tuple[str, list[str], list[str]]]:
        nonlocal scans
        scans += 1
        return real(top)

    monkeypatch.setattr(os, "walk", counting)
    model.walk(tmp_path, "*.py")
    model.walk(tmp_path, "*.md")
    assert scans == 2
    scans = 0
    with model.walk_cache():
        model.walk(tmp_path, "*.py")
        model.walk(tmp_path, "*.md", 2, ("docs",))
        model.walk(tmp_path, "*")
    assert scans == 1


def test_the_cache_ends_with_its_block_so_a_later_write_is_seen(tmp_path: Path) -> None:
    _make(tmp_path)
    with model.walk_cache():
        model.walk(tmp_path, "*.py")
    (tmp_path / "late.py").write_text("")
    assert tmp_path / "late.py" in model.walk(tmp_path, "*.py")


def test_repeated_walk_queries_reuse_filtering_but_return_independent_lists(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "one.py").touch()
    expected = tmp_path / "one.py"
    real = type(tmp_path).__truediv__
    calls: list[str] = []

    def joined(path: Path, name: str) -> Path:
        calls.append(name)
        return real(path, name)

    monkeypatch.setattr(type(tmp_path), "__truediv__", joined)
    with model.walk_cache():
        first = model.walk(tmp_path, "*.py")
        count = len(calls)
        first.clear()
        assert model.walk(tmp_path, "*.py") == [expected]
        assert len(calls) == count
        assert model.walk(tmp_path, "*.txt") == []
    (tmp_path / "two.py").touch()
    assert len(model.walk(tmp_path, "*.py")) == 2
