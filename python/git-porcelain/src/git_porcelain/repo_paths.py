from __future__ import annotations

import os
import stat
import unicodedata
from pathlib import PureWindowsPath
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

__all__ = ["MAX_PATH_BYTES", "PLAIN_FILE_MODE", "dot_git", "unsafe_checkout_deletion", "unsafe_checkout_file", "unsafe_repo_path"]

MAX_PATH_BYTES: Final = 255
PLAIN_FILE_MODE: Final = "100644"


def _normalized_name(name: str) -> str:
    return "".join(c for c in name if unicodedata.category(c) != "Cf").casefold()


def _metadata_name(name: str) -> str:
    return _normalized_name(name).split(":", 1)[0].rstrip(" .")


def dot_git(name: str) -> bool:
    return _metadata_name(name) in {".git", "git~1"}


def unsafe_repo_path(path: str) -> str | None:
    parts = path.split("/")
    rules = (
        (not path, "empty path"),
        (path.startswith("/"), "POSIX absolute path"),
        (PureWindowsPath(path).is_absolute(), "Windows absolute path"),
        (any(len(part.encode("utf-8", "surrogatepass")) > MAX_PATH_BYTES for part in parts), "path segment over 255 bytes"),
        (any(c in path for c in "\0\n\\"), "NUL, newline or backslash in path"),
        (".." in parts, ".. component"),
        (any(part in {"", "."} for part in parts), "empty or . component"),
        (any(_metadata_name(part) == "git~1" for part in parts), "NTFS short-name alias of .git"),
        (any(dot_git(part) for part in parts), "dot-git name"),
    )
    return next((why for bad, why in rules if bad), None)


def _unsafe_checkout_path(path: str) -> str | None:
    return unsafe_repo_path(path) or (
        "dot-git name" if any(_normalized_name(part).startswith(".git") for part in path.split("/")) else None
    )


def _baseline_reason(path: str, baseline: Mapping[str, tuple[str, str]]) -> str | None:
    if (was := baseline.get(path)) is not None and was[0] != PLAIN_FILE_MODE:
        return f"baseline mode is {was[0]}, only {PLAIN_FILE_MODE} files may be changed"
    parts = path.split("/")
    return "a folder of the path is a file in the baseline" if any("/".join(parts[:d]) in baseline for d in range(1, len(parts))) else None


def _folder_reason(root: Path, parts: list[str]) -> str | None:
    for depth in range(1, len(parts)):
        folder = "/".join(parts[:depth])
        try:
            mode = os.lstat(root / folder).st_mode
        except OSError:
            return f"folder {folder!r} is missing or unreadable"
        if not stat.S_ISDIR(mode):
            return f"folder {folder!r} is a symlink" if stat.S_ISLNK(mode) else f"folder {folder!r} is not a directory"
    return None


def _file_reason(root: Path, path: str, file_cap: int) -> str | None:
    try:
        entry = os.lstat(root / path)
    except OSError:
        return "file is missing or unreadable"
    if stat.S_ISLNK(entry.st_mode):
        return "file is a symlink"
    if not stat.S_ISREG(entry.st_mode):
        return "not a plain file"
    if entry.st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH):
        return "file has an execute bit"
    return f"file is {entry.st_size} bytes, over the limit of {file_cap}" if entry.st_size > file_cap else None


def unsafe_checkout_file(root: Path, path: str, *, file_cap: int, baseline: Mapping[str, tuple[str, str]] | None = None) -> str | None:
    return (
        _unsafe_checkout_path(path)
        or (None if baseline is None else _baseline_reason(path, baseline))
        or _folder_reason(root, path.split("/"))
        or _file_reason(root, path, file_cap)
    )


def unsafe_checkout_deletion(root: Path, path: str, *, baseline: Mapping[str, tuple[str, str]]) -> str | None:
    if (text := _unsafe_checkout_path(path)) is not None:
        return text
    if path not in baseline:
        return "path is not in the baseline"
    if (why := _baseline_reason(path, baseline)) is not None:
        return why
    if os.path.lexists(root / path):
        return "path is still in the checkout"
    parts = path.split("/")
    for depth in range(1, len(parts)):
        folder = root.joinpath(*parts[:depth])
        if folder.is_symlink() or (os.path.lexists(folder) and not folder.is_dir()):
            return f"folder {'/'.join(parts[:depth])!r} is not a real directory"
    return None
