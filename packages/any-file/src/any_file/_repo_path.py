"""Is a path an outside party proposed a safe repo-relative file path? One answer, with the cause named."""

from __future__ import annotations

import unicodedata
from pathlib import PureWindowsPath

from any_file._errors import AnyFileError
from any_file._repo_path_cause import RepoPathCause

#: Per-segment UTF-8 byte limit on common file systems (NAME_MAX).
MAX_PATH_BYTES = 255
_FORBIDDEN = "\0\n\\"


class UnsafeRepoPathError(AnyFileError):
    """A repo path refused; :attr:`value` is the path and :attr:`why` says why."""

    def __init__(self, value: str, why: RepoPathCause) -> None:
        self.why = why
        super().__init__(f"unsafe repo path {value!r}: {why.value}", value)


def _metadata_name(name: str) -> str:
    normalized = "".join(c for c in name if unicodedata.category(c) != "Cf").casefold()
    return normalized.split(":", 1)[0].rstrip(" .")


def dot_git(name: str) -> bool:
    """Whether ``name`` is Git's metadata directory, including filesystem aliases and alternate data streams.

    HFS+ drops zero-width and bidi marks, so Unicode format characters (category Cf) are removed and the name is case
    folded before the test: ``.G\\u200bIT`` is ``.git``.
    """
    return _metadata_name(name) in {".git", "git~1"}


def unsafe_path(path: str, *, root: str = "", excluded: tuple[str, ...] = (), max_bytes: int = MAX_PATH_BYTES) -> RepoPathCause | None:
    """The first reason ``path`` is not a safe repo-relative file path, or ``None`` when it is safe.

    Safe means: at most ``max_bytes`` UTF-8 bytes per segment, no NUL, newline or backslash, under ``root`` (a prefix such as
    ``"docs/"``), under no ``excluded`` prefix (compared case-folded: macOS ignores case), something below the root, and
    no empty, ``.`` or ``..`` part nor a part that :func:`dot_git` matches.
    """
    parts = path.split("/")
    folded = path.casefold()
    checks = (
        (RepoPathCause.TOO_LONG, any(len(part.encode("utf-8", "surrogatepass")) > max_bytes for part in parts)),
        (RepoPathCause.POSIX_ABSOLUTE, path.startswith("/")),
        (RepoPathCause.WINDOWS_ABSOLUTE, PureWindowsPath(path).is_absolute()),
        (RepoPathCause.FORBIDDEN_CHARACTER, any(c in path for c in _FORBIDDEN)),
        (RepoPathCause.OUTSIDE_ROOT, not path.startswith(root)),
        (RepoPathCause.EXCLUDED, any(folded.startswith(prefix.casefold()) for prefix in excluded)),
        (RepoPathCause.NO_FILE_NAME, len(path) <= len(root)),
        (RepoPathCause.PARENT_PART, ".." in parts),
        (RepoPathCause.BAD_PART, any(part in {"", "."} for part in parts)),
        (RepoPathCause.NTFS_ALIAS, any(_metadata_name(part) == "git~1" for part in parts)),
        (RepoPathCause.DOT_GIT, any(dot_git(part) for part in parts)),
    )
    return next((cause for cause, hit in checks if hit), None)


def repo_path(path: str, *, root: str = "", excluded: tuple[str, ...] = (), max_bytes: int = MAX_PATH_BYTES) -> str:
    """``path`` unchanged when :func:`unsafe_path` finds nothing wrong, else :class:`UnsafeRepoPathError` naming path and cause."""
    why = unsafe_path(path, root=root, excluded=excluded, max_bytes=max_bytes)
    if why is not None:
        raise UnsafeRepoPathError(path, why)
    return path
