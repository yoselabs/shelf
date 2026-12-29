from __future__ import annotations

import os

from content_digest import digest_text

BASE = 21000
SPAN = 8000

_SEP = "\0"


def preferred_port(repo: str | os.PathLike[str], worktree: str | os.PathLike[str], role: str) -> int:
    parts = (os.fspath(repo), os.fspath(worktree), role)
    if any(_SEP in part for part in parts):
        msg = "repo, worktree and role must not contain a NUL"
        raise ValueError(msg)
    return BASE + int(digest_text(_SEP.join(parts), length=16), 16) % SPAN
