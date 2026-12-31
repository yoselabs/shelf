from __future__ import annotations

import os
import subprocess
from datetime import date
from typing import TYPE_CHECKING

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from stream_proc.testing import popen_from_run

from blueprint import escape_ledger, floor, init, listing, model, projects, stack_manifests

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from blueprint.testing import Repo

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


def test_discovery_sees_manifest_edits_after_each_scan(tmp_path: Path) -> None:
    manifest = tmp_path / "pyproject.toml"
    manifest.write_text('[project]\nname = "demo"\nversion = "0"\n')
    with model.walk_cache():
        assert projects.discover(tmp_path)[0].languages == ("python",)
        assert stack_manifests.manifest_files(tmp_path, ()) == {"python": ["pyproject.toml"]}
    manifest.unlink()
    (tmp_path / "go.mod").write_text("module demo\n")
    with model.walk_cache():
        assert projects.discover(tmp_path)[0].languages == ("go",)
        assert stack_manifests.manifest_files(tmp_path, ()) == {"go": ["go.mod"]}


def test_planning_lists_the_repo_once_and_sees_writes_between_plans(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    scans: list[Path] = []
    real = os.walk

    def counting(top: Path) -> Iterator[tuple[str, list[str], list[str]]]:
        scans.append(top)
        return real(top)

    monkeypatch.setattr(os, "walk", counting)
    before = init.plan_steps(repo.root, (), repo.env, hooks=False, beads=False, drift=())
    assert scans.count(repo.root) == 1
    repo.write("pyproject.toml", '[project]\nname = "demo"\nversion = "0"\n')
    repo.write("src/demo/__init__.py", "")
    scans.clear()
    after = init.plan_steps(repo.root, ("python-uv",), repo.env, hooks=False, beads=False, drift=())
    assert scans.count(repo.root) == 1
    preset = "the linter preset tables absent from pyproject.toml"
    assert preset not in before
    assert preset in after


@pytest.mark.parametrize("phase", ["floor", "settings"])
def test_adoption_judgements_share_scans_only_until_the_next_edit(repo: Repo, monkeypatch: pytest.MonkeyPatch, phase: str) -> None:
    repo.write("pyproject.toml", '[project]\nname = "demo"\nversion = "0"\n')
    repo.write("src/demo/app.py", "value = 1\n")
    scans: list[Path] = []
    listings: list[tuple[str, ...]] = []
    real_walk = os.walk
    real_run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run

    def walking(top: Path) -> Iterator[tuple[str, list[str], list[str]]]:
        scans.append(top)
        return real_walk(top)

    def running(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if tuple(argv) == ("git", *listing.LS_FILES):
            listings.append(tuple(argv))
        return real_run(argv, **kwargs)

    def judged() -> object:
        today = date(2026, 12, 30)
        if phase == "floor":
            return floor.judged(repo.root, today).found
        return escape_ledger.judge(repo.root, today, escape_ledger.SETTINGS).debt

    monkeypatch.setattr(os, "walk", walking)
    monkeypatch.setattr(subprocess, "run", running)

    def running_text(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return running(argv, **{**kwargs, "text": True})

    monkeypatch.setattr(subprocess, "Popen", popen_from_run(running_text))
    before = judged()
    assert scans.count(repo.root) == 1
    assert len(listings) == 1
    repo.write("late.py", "value = 2\n")
    repo.write(".codespellrc", "[codespell]\nignore-words-list = example\n")
    scans.clear()
    listings.clear()
    assert judged() != before
    assert scans.count(repo.root) == 1
    assert len(listings) == 1
