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
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

__all__ = ["MAX_PATH_BYTES", "PLAIN_FILE_MODE", "dot_git", "unsafe_checkout_file", "unsafe_repo_path"]

#: Longest path git tooling on common file systems accepts.
MAX_PATH_BYTES: Final = 255
#: The one tree-entry mode a plain file has (``120000`` is a symlink, ``160000`` a submodule, ``100755`` executable).
PLAIN_FILE_MODE: Final = "100644"


def dot_git(name: str) -> bool:
    """A name that starts with ``.git`` for git or for a file system that ignores case and format characters."""
    return "".join(c for c in name if unicodedata.category(c) != "Cf").casefold().startswith(".git")


def unsafe_repo_path(path: str) -> str | None:
    """Why ``path`` may not be committed, from its text alone: empty, absolute, over ``MAX_PATH_BYTES`` bytes, holding NUL, newline or a
    backslash, an empty, ``.`` or ``..`` component, or a component that is ``.git``-like. ``None`` when it is safe."""
    if not path:
        return "empty path"
    if path.startswith("/"):
        return "absolute path"
    if len(path.encode("utf-8", "surrogatepass")) > MAX_PATH_BYTES:
        return "path over 255 bytes"
    if any(c in path for c in "\0\n\\"):
        return "NUL, newline or backslash in path"
    parts = path.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        return "empty, . or .. component"
    return "dot-git name" if any(dot_git(part) for part in parts) else None


def unsafe_checkout_file(root: Path, path: str, *, file_cap: int, baseline: Mapping[str, tuple[str, str]] | None = None) -> str | None:
    """Why the file ``path`` under checkout ``root`` may not be committed, or ``None``. The text rules of ``unsafe_repo_path`` first,
    then one ``lstat`` per component: every folder on the way is a real directory (never a symlink), the file is a regular file
    (``lstat``: a symlink is refused, never followed) without an execute bit and at most ``file_cap`` bytes. Given ``baseline`` (a
    tree's ``files``: path to mode and sha), the path must be absent there or a ``100644`` file, and no folder of it may be a file
    there: replacing a symlink, submodule or executable by a plain file is a type change."""
    if (text := unsafe_repo_path(path)) is not None:
        return text
    parts = path.split("/")
    if baseline is not None:
        if (was := baseline.get(path)) is not None and was[0] != PLAIN_FILE_MODE:
            return f"baseline mode is {was[0]}, only {PLAIN_FILE_MODE} files may be changed"
        if any("/".join(parts[:depth]) in baseline for depth in range(1, len(parts))):
            return "a folder of the path is a file in the baseline"
    for depth in range(1, len(parts)):
        folder = "/".join(parts[:depth])
        try:
            entry = os.lstat(root / folder)
        except OSError:
            return f"folder {folder!r} is missing or unreadable"
        if not stat.S_ISDIR(entry.st_mode):
            return f"folder {folder!r} is a symlink" if stat.S_ISLNK(entry.st_mode) else f"folder {folder!r} is not a directory"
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
