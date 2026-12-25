"""Reading the repo's files: TOML helpers, the cached tree walk, Dockerfile and Python-folder discovery.

Split out of model.py: no check type here, so config and facts can read files without the check model.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from contextvars import ContextVar
from fnmatch import fnmatch
from pathlib import Path
from typing import TYPE_CHECKING, cast

from blueprint import reads

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from blueprint.listing import FileListing

# Never walked: tool caches, environments and build output hold no repo decisions, and a
# virtualenv alone can be gigabytes.
SKIP_DIRS = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        ".mypy_cache",
        ".ruff_cache",
        ".pytest_cache",
        ".pyrefly_cache",
        "worktrees",
        ".claude",
        ".worktrees",
        ".turbo",
        ".hypothesis",
        "bin",
        "obj",
        "dist",
        "build",
        "target",
    }
)
# A Unity project's caches and per-user state, skipped only beside its ProjectSettings/: elsewhere a
# folder named Library can be source.
UNITY_CACHES = frozenset({"Library", "Temp", "Logs", "UserSettings"})


def toml_table(data: object, *keys: str) -> dict[str, object]:
    """The table at `keys` inside parsed TOML; empty when a key is missing or not a table."""
    for key in keys:
        data = data.get(key) if isinstance(data, dict) else None
    return data if isinstance(data, dict) else {}


def as_list(value: object) -> list[object]:
    """`value` when it is a parsed array (TOML or JSON), else an empty list."""
    return cast("list[object]", value) if isinstance(value, list) else []


def as_tables(value: object) -> list[dict[str, object]]:
    """The tables of a TOML array of tables (anything else in the array is dropped)."""
    return [cast("dict[str, object]", v) for v in as_list(value) if isinstance(v, dict)]


def as_strs(value: object) -> list[str]:
    """The strings of a TOML array (anything else in the array is dropped)."""
    return [v for v in as_list(value) if isinstance(v, str)]


def is_skipped(rel: str, skip: tuple[str, ...]) -> bool:
    """Whether the repo-relative slash path `rel` is, or lies under, one of the `skip` paths (a folder or a glob)."""
    return any(fnmatch(rel, p.rstrip("/")) or rel.startswith(p.rstrip("/") + "/") for p in skip)


_Folder = tuple[Path, str, int, list[str]]  # the folder, its repo-relative slash path ("" for the root), its depth, its file names
_TREES: ContextVar[dict[Path, list[_Folder]] | None] = ContextVar("blueprint_trees", default=None)


_LISTINGS: ContextVar[dict[Path, FileListing | None] | None] = ContextVar("blueprint_listings", default=None)


def listed_once(root: Path, ask: Callable[[], FileListing | None]) -> FileListing | None:
    """`ask()`, git's listing of `root`; inside `walk_cache` it is asked once per root."""
    cache = _LISTINGS.get()
    if cache is None:
        return ask()
    key = root.resolve()
    if key not in cache:
        cache[key] = ask()
    return cache[key]


@contextmanager
def walk_cache() -> Generator[None]:
    """Read-only runs only: inside, each root is listed once and every `walk` filters that listing (a run walks one tree hundreds of times).

    Nothing a run writes shows up in a cached listing, so a command that writes files must not use it.
    """
    if _TREES.get() is not None:  # already inside one: share its listings
        yield
        return
    token, listings = _TREES.set({}), _LISTINGS.set({})
    try:
        yield
    finally:
        _TREES.reset(token)
        _LISTINGS.reset(listings)


def _listing(root: Path) -> list[_Folder]:
    """Every folder under `root` that SKIP_DIRS and the Unity caches leave in, parents first."""
    reads.everything()
    cache = _TREES.get()
    if cache is not None and root in cache:
        return cache[root]
    found: list[_Folder] = []
    for here, dirs, files in os.walk(root):
        here_path = Path(here)
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not (d in UNITY_CACHES and (here_path / "ProjectSettings").is_dir())]
        parts = here_path.relative_to(root).parts
        found.append((here_path, "/".join(parts), len(parts), files))
    if cache is not None:
        cache[root] = found
    return found


def walk(root: Path, pattern: str, max_depth: int | None = None, skip: tuple[str, ...] = ()) -> list[Path]:
    """Files under `root` matching `pattern`, skipping SKIP_DIRS and the repo-declared `skip` paths, at most `max_depth` levels down."""
    found: list[Path] = []
    pruned: set[str] = set()
    for here, rel, depth, files in _listing(root):
        if rel:
            parent = rel.rpartition("/")[0]
            if (parent and parent in pruned) or (max_depth is not None and depth >= max_depth) or (skip and is_skipped(rel, skip)):
                pruned.add(rel)
                continue
        found.extend(
            here / name for name in files if fnmatch(name, pattern) and not (skip and is_skipped(f"{rel}/{name}" if rel else name, skip))
        )
    return sorted(found)


# Image build files by name: `Dockerfile`, `test.Dockerfile`, `Dockerfile.dev`, `Containerfile`; not their `.dockerignore`.
DOCKERFILES = ("Dockerfile", "*.Dockerfile", "Dockerfile.*", "Containerfile")


def dockerfiles(root: Path, skip: tuple[str, ...] = ()) -> list[Path]:
    """The image build files within three levels of `root`."""
    found = {p for pattern in DOCKERFILES for p in walk(root, pattern, 3, skip) if not p.name.endswith(".dockerignore")}
    return sorted(found)


# Folders one level down that never hold the repo's own code base: fixtures and samples, workspace members, docs.
_NOT_STACK_FOLDERS = frozenset(
    {"packages", "tests", "test", "fixtures", "examples", "example", "docs", "vendor", "third_party", "testdata"}
)


def python_folder(repo: Path, skip: tuple[str, ...] = ()) -> str | None:
    """The folder holding the Python code base's `pyproject.toml`: "." at the root, else the one folder below it that does (ADR 0034).

    A root manifest wins. Below the root a folder counts only when it is the only one with a manifest (two Python folders are two
    projects, not a backend) and is no workspace member (`packages/*`), fixture, example or dependency folder.
    """
    if (repo / "pyproject.toml").is_file():
        return "."
    below = sorted({p.parent.name for p in walk(repo, "pyproject.toml", 2, skip) if p.parent != repo} - _NOT_STACK_FOLDERS)
    return below[0] if len(below) == 1 else None
