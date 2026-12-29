from __future__ import annotations

import unicodedata
from pathlib import PureWindowsPath

from any_file._errors import AnyFileError
from any_file._repo_path_cause import RepoPathCause

MAX_PATH_BYTES = 255
_FORBIDDEN = "\0\n\\"


class UnsafeRepoPathError(AnyFileError):
    def __init__(self, value: str, why: RepoPathCause) -> None:
        self.why = why
        super().__init__(f"unsafe repo path {value!r}: {why.value}", value)


def _metadata_name(name: str) -> str:
    normalized = "".join(c for c in name if unicodedata.category(c) != "Cf").casefold()
    return normalized.split(":", 1)[0].rstrip(" .")


def dot_git(name: str) -> bool:
    return _metadata_name(name) in {".git", "git~1"}


def unsafe_path(path: str, *, root: str = "", excluded: tuple[str, ...] = (), max_bytes: int = MAX_PATH_BYTES) -> RepoPathCause | None:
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
    why = unsafe_path(path, root=root, excluded=excluded, max_bytes=max_bytes)
    if why is not None:
        raise UnsafeRepoPathError(path, why)
    return path
