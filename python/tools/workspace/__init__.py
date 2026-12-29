from __future__ import annotations

import fnmatch
import tomllib
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


_MANIFEST_DEPTH = 2


def workspace_root(root: Path) -> Path:
    for manifest in [root / "pyproject.toml", *sorted(root.glob("*/pyproject.toml"))]:
        if manifest.is_file() and "workspace" in tomllib.loads(manifest.read_text(encoding="utf-8")).get("tool", {}).get("uv", {}):
            return manifest.parent
    return root


def repository(root: Path) -> Path:
    root = root.resolve()
    return next((p for p in (root, *root.parents) if (p / ".git").exists()), root)


def member_paths(root: Path) -> dict[str, str]:
    workspace = workspace_root(root)
    manifest = workspace / "pyproject.toml"
    data = tomllib.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else {}
    config = data.get("tool", {}).get("uv", {}).get("workspace", {})
    excluded = {p for pattern in config.get("exclude", []) for p in sorted(workspace.glob(pattern))}
    return {
        path.name: path.relative_to(root).as_posix()
        for path in sorted({p for pattern in config.get("members", []) for p in sorted(workspace.glob(pattern))})
        if path not in excluded and (path / "pyproject.toml").is_file()
    }


def package_path(root: Path, name: str) -> Path:
    return root / member_paths(root)[name]


def _matches(path: str, pattern: str) -> bool:
    parts, glob = PurePosixPath(path).parts, PurePosixPath(pattern).parts

    def matches(parts: tuple[str, ...], glob: tuple[str, ...]) -> bool:
        if not glob:
            return not parts
        if glob[0] == "**":
            return matches(parts, glob[1:]) or (bool(parts) and matches(parts[1:], glob))
        return bool(parts) and fnmatch.fnmatchcase(parts[0], glob[0]) and matches(parts[1:], glob[1:])

    return matches(parts, glob)


def _revision(repo: Path, rev: str, git: Callable[..., str | None]) -> tuple[PurePosixPath, dict[str, list[str]], list[str]] | None:
    repo = repository(repo)
    paths = (git(repo, "ls-tree", "-r", "--name-only", rev) or "").splitlines()
    for manifest in (p for p in paths if PurePosixPath(p).name == "pyproject.toml" and len(PurePosixPath(p).parts) <= _MANIFEST_DEPTH):
        text = git(repo, "show", f"{rev}:{manifest}")
        data = tomllib.loads(text) if text else {}
        config = data.get("tool", {}).get("uv", {}).get("workspace")
        if config is None:
            continue
        return PurePosixPath(manifest).parent, config, paths
    return None


def revision_workspace(repo: Path, rev: str, git: Callable[..., str | None]) -> PurePosixPath:
    layout = _revision(repo, rev, git)
    if layout is None:
        raise KeyError(rev)
    return layout[0]


def revision_members(repo: Path, rev: str, git: Callable[..., str | None]) -> dict[str, str]:
    layout = _revision(repo, rev, git)
    if layout is None:
        return {}
    parent, config, paths = layout
    return {
        PurePosixPath(path).parent.name: str(PurePosixPath(path).parent)
        for path in paths
        if PurePosixPath(path).name == "pyproject.toml"
        and PurePosixPath(path).parent != parent
        and PurePosixPath(path).is_relative_to(parent)
        and any(_matches(str(PurePosixPath(path).parent.relative_to(parent)), p) for p in config.get("members", []))
        and not any(_matches(str(PurePosixPath(path).parent.relative_to(parent)), p) for p in config.get("exclude", []))
    }


def revision_package(repo: Path, rev: str, name: str, git: Callable[..., str | None]) -> str:
    return revision_members(repo, rev, git)[name]
