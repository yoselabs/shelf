"""The causes a repo path is refused for (an enum kept apart from the error that carries one)."""

from __future__ import annotations

import enum


class RepoPathCause(enum.Enum):
    """Why a repo path is refused."""

    TOO_LONG = "path segment over the UTF-8 byte limit"
    FORBIDDEN_CHARACTER = "holds a NUL, newline or backslash"
    OUTSIDE_ROOT = "is not under the root"
    EXCLUDED = "is under an excluded prefix"
    NO_FILE_NAME = "names nothing below the root"
    POSIX_ABSOLUTE = "is a POSIX absolute path"
    WINDOWS_ABSOLUTE = "is a Windows absolute path"
    PARENT_PART = "has a '..' part"
    BAD_PART = "has an empty or '.' part"
    NTFS_ALIAS = "has an NTFS short-name alias of '.git'"
    DOT_GIT = "has a '.git' segment"
