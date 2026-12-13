"""Git's own rules for a path an untrusted author (an agent) wants committed.

``unsafe_repo_path`` judges the text of a repository-relative path; ``unsafe_checkout_file`` also looks at the checkout (no symlink on
the way, a plain file, no execute bit, a size cap) and at the baseline tree it replaces. Both return a short reason, or ``None`` when
the path is safe. What a file's content must not hold (a credential signature) is the caller's policy and not decided here.

A name is ``.git``-like after format characters (Unicode category Cf: zero-width and bidi marks) are removed and the rest is case
folded: HFS+ and NTFS ignore both, so a U+200B inside ``.git`` would otherwise reach git's own directory.
"""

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

#: Per-segment UTF-8 byte limit on common file systems (NAME_MAX).
MAX_PATH_BYTES: Final = 255
#: The one tree-entry mode a plain file has (``120000`` is a symlink, ``160000`` a submodule, ``100755`` executable).
PLAIN_FILE_MODE: Final = "100644"


def _normalized_name(name: str) -> str:
    return "".join(c for c in name if unicodedata.category(c) != "Cf").casefold()


def _metadata_name(name: str) -> str:
    return _normalized_name(name).split(":", 1)[0].rstrip(" .")


def dot_git(name: str) -> bool:
    """A Git metadata directory name, including filesystem aliases and alternate data streams."""
    return _metadata_name(name) in {".git", "git~1"}


def unsafe_repo_path(path: str) -> str | None:
    """Why ``path`` may not be inspected, from its text alone: empty, absolute, a segment over ``MAX_PATH_BYTES`` bytes,
    holding NUL, newline or a backslash, an empty, ``.`` or ``..`` component, or a component that is ``.git``-like.
    ``None`` when it is safe."""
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
    """Checkout writes also reserve every normalized ``.git`` prefix, including Git configuration files."""
    return unsafe_repo_path(path) or (
        "dot-git name" if any(_normalized_name(part).startswith(".git") for part in path.split("/")) else None
    )


def _baseline_reason(path: str, baseline: Mapping[str, tuple[str, str]]) -> str | None:
    """A baseline entry for the path that is not a plain file, or a folder of the path that is a file there."""
    if (was := baseline.get(path)) is not None and was[0] != PLAIN_FILE_MODE:
        return f"baseline mode is {was[0]}, only {PLAIN_FILE_MODE} files may be changed"
    parts = path.split("/")
    return "a folder of the path is a file in the baseline" if any("/".join(parts[:d]) in baseline for d in range(1, len(parts))) else None


def _folder_reason(root: Path, parts: list[str]) -> str | None:
    """The first folder on the way to the path that is not a real directory (one ``lstat`` each)."""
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
    """Why the file ``path`` under checkout ``root`` may not be committed, or ``None``. The inspection text rules plus the reserved
    normalized ``.git`` prefix first,
    then one ``lstat`` per component: every folder on the way is a real directory (never a symlink), the file is a regular file
    (``lstat``: a symlink is refused, never followed) without an execute bit and at most ``file_cap`` bytes. Given ``baseline`` (a
    tree's ``files``: path to mode and sha), the path must be absent there or a ``100644`` file, and no folder of it may be a file
    there: replacing a symlink, submodule or executable by a plain file is a type change."""
    return (
        _unsafe_checkout_path(path)
        or (None if baseline is None else _baseline_reason(path, baseline))
        or _folder_reason(root, path.split("/"))
        or _file_reason(root, path, file_cap)
    )


def unsafe_checkout_deletion(root: Path, path: str, *, baseline: Mapping[str, tuple[str, str]]) -> str | None:
    """Why deleting ``path`` may not be committed, or ``None``: the checkout text rules (including the reserved ``.git`` prefix), a
    ``100644`` file in ``baseline`` (a tree's ``files``),
    no folder of it a file there, nothing at the path in the checkout, and every folder on the way a real directory or absent."""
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
