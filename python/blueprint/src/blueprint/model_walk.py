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
UNITY_CACHES = frozenset({"Library", "Temp", "Logs", "UserSettings"})
_TOOL_LOCKS = (".config", "mise", "locks")


def toml_table(data: object, *keys: str) -> dict[str, object]:
    for key in keys:
        data = data.get(key) if isinstance(data, dict) else None
    return data if isinstance(data, dict) else {}


def as_list(value: object) -> list[object]:
    return cast("list[object]", value) if isinstance(value, list) else []


def as_tables(value: object) -> list[dict[str, object]]:
    return [cast("dict[str, object]", v) for v in as_list(value) if isinstance(v, dict)]


def as_strs(value: object) -> list[str]:
    return [v for v in as_list(value) if isinstance(v, str)]


def is_skipped(rel: str, skip: tuple[str, ...]) -> bool:
    return any(fnmatch(rel, p.rstrip("/")) or rel.startswith(p.rstrip("/") + "/") for p in skip)


def repository_root(path: Path) -> Path:
    here = path.resolve()
    return next((folder for folder in (here, *here.parents) if (folder / ".git").exists()), here)


_Folder = tuple[Path, str, int, list[str]]
_Query = tuple[Path, str, int | None, tuple[str, ...]]
_QUERIES: ContextVar[dict[_Query, tuple[Path, ...]] | None] = ContextVar("blueprint_walk_queries", default=None)
_TREES: ContextVar[dict[Path, list[_Folder]] | None] = ContextVar("blueprint_trees", default=None)


_LISTINGS: ContextVar[dict[Path, FileListing | None] | None] = ContextVar("blueprint_listings", default=None)
_MEMO: ContextVar[dict[tuple[str, Path], object] | None] = ContextVar("blueprint_walk_memo", default=None)


def walk_memo() -> dict[tuple[str, Path], object] | None:
    reads.everything()
    return _MEMO.get()


def listed_once(root: Path, ask: Callable[[], FileListing | None]) -> FileListing | None:
    cache = _LISTINGS.get()
    if cache is None:
        return ask()
    key = root.resolve()
    if key not in cache:
        cache[key] = ask()
    return cache[key]


@contextmanager
def walk_cache() -> Generator[None]:
    if _TREES.get() is not None:
        yield
        return
    token, listings = _TREES.set({}), _LISTINGS.set({})
    memo = _MEMO.set({})
    queries = _QUERIES.set({})
    try:
        yield
    finally:
        _TREES.reset(token)
        _LISTINGS.reset(listings)
        _MEMO.reset(memo)
        _QUERIES.reset(queries)


def _listing(root: Path) -> list[_Folder]:
    reads.everything()
    cache = _TREES.get()
    if cache is not None and root in cache:
        return cache[root]
    found: list[_Folder] = []
    for here, dirs, files in os.walk(root):
        here_path = Path(here)
        parts = here_path.relative_to(root).parts
        dirs[:] = [
            d
            for d in dirs
            if d not in SKIP_DIRS and (*parts, d) != _TOOL_LOCKS and not (d in UNITY_CACHES and (here_path / "ProjectSettings").is_dir())
        ]
        found.append((here_path, "/".join(parts), len(parts), files))
    if cache is not None:
        cache[root] = found
    return found


def walk(root: Path, pattern: str, max_depth: int | None = None, skip: tuple[str, ...] = ()) -> list[Path]:
    reads.everything()
    cache = _QUERIES.get()
    key = (root, pattern, max_depth, skip)
    if cache is not None and key in cache:
        return list(cache[key])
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
    result = sorted(found)
    if cache is not None:
        cache[key] = tuple(result)
    return result


DOCKERFILES = ("Dockerfile", "*.Dockerfile", "Dockerfile.*", "Containerfile")


def dockerfiles(root: Path, skip: tuple[str, ...] = ()) -> list[Path]:
    found = {p for pattern in DOCKERFILES for p in walk(root, pattern, 3, skip) if not p.name.endswith(".dockerignore")}
    return sorted(found)


_NOT_STACK_FOLDERS = frozenset({"packages", "tests", "test", "examples", "example", "docs", "vendor", "third_party", "testdata"})


def python_folder(repo: Path, skip: tuple[str, ...] = ()) -> str | None:
    if (repo / "pyproject.toml").is_file():
        return "."
    below = sorted({p.parent.name for p in walk(repo, "pyproject.toml", 2, skip) if p.parent != repo} - _NOT_STACK_FOLDERS)
    return below[0] if len(below) == 1 else None
