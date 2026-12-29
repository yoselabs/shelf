from __future__ import annotations

import stat
from typing import TYPE_CHECKING

from any_document_store.errors import DocumentStoreError

if TYPE_CHECKING:
    from os import stat_result
    from pathlib import Path


class InspectionError(DocumentStoreError, ValueError):
    pass


def inspect_path(path: Path) -> stat_result | None:
    return checked_path(path, follow_symlinks=True)


def inspect_link(path: Path) -> stat_result | None:
    return checked_path(path, follow_symlinks=False)


def checked_path(path: Path, *, follow_symlinks: bool) -> stat_result | None:
    try:
        return probe_path(path, follow_symlinks=follow_symlinks)
    except OSError as error:
        message = f"storage inspection failed for {path}: {error}"
        raise InspectionError(message) from error


def probe_path(path: Path, *, follow_symlinks: bool) -> stat_result | None:
    try:
        return path.stat() if follow_symlinks else path.lstat()
    except FileNotFoundError:
        if not follow_symlinks:
            return None
    try:
        path.lstat()
    except FileNotFoundError:
        return None
    message = f"storage path cannot be inspected: {path}"
    raise InspectionError(message)


def validate_destinations(base: Path, paths: set[Path]) -> None:
    for path in sorted(paths):
        if not path.is_relative_to(base) or ".." in path.relative_to(base).parts:
            message = f"destination outside canonical base: {path}"
            raise ValueError(message)
        for parent in (path, *path.parents):
            inspected = inspect_link(parent)
            if inspected is not None and stat.S_ISLNK(inspected.st_mode):
                message = f"destination must not traverse a symlink: {parent}"
                raise ValueError(message)
            if (parent != path or parent == base) and inspected is not None and not stat.S_ISDIR(inspected.st_mode):
                message = f"destination ancestor is not a directory: {parent}"
                raise ValueError(message)
            if parent == base:
                break
        if not path.resolve().is_relative_to(base):
            message = f"destination outside canonical base: {path}"
            raise ValueError(message)
