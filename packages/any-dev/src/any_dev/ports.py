"""The number a worktree's service asks for first: stable per (repo, worktree, role), below the OS's ephemeral range."""

from __future__ import annotations

import os

from content_digest import digest_text

BASE = 21000
SPAN = 8000  # 21000..28999: under macOS's 49152 and Linux's 32768 ephemeral floors, so port-0 binds and outbound connections stay out

# A NUL cannot occur in a path, so it keeps ("a", "bc") and ("ab", "c") apart.
_SEP = "\0"


def preferred_port(repo: str | os.PathLike[str], worktree: str | os.PathLike[str], role: str) -> int:
    """``BASE`` plus the first 64 bits of sha256 over (repo, worktree, role), modulo ``SPAN``; the same in every process.

    Pure: no probe, no state. It is the number to ask for first so a worktree's url stays put between sessions; the
    kernel's answer to a bind is the truth, never this number. Two inputs can hash alike (1 in ``SPAN``): harmless, the second
    holder walks on.
    """
    parts = (os.fspath(repo), os.fspath(worktree), role)
    if any(_SEP in part for part in parts):
        msg = "repo, worktree and role must not contain a NUL"
        raise ValueError(msg)
    return BASE + int(digest_text(_SEP.join(parts), length=16), 16) % SPAN
