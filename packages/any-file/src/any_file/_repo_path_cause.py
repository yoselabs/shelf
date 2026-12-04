"""The causes a repo path is refused for (an enum kept apart from the error that carries one)."""

from __future__ import annotations

import enum


class RepoPathCause(enum.Enum):
    """Why a repo path is refused."""

    TOO_LONG = "too long"
    FORBIDDEN_CHARACTER = "holds a NUL, newline or backslash"
    OUTSIDE_ROOT = "is not under the root"
    EXCLUDED = "is under an excluded prefix"
    NO_FILE_NAME = "names nothing below the root"
    BAD_PART = "has an empty, '.' or '..' part"
    DOT_GIT = "has a part that starts with '.git'"
