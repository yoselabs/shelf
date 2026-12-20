"""``restart_on``: has a file a service watches been saved? Polled by size and mtime, stdlib only; a ``stat``, never an ``open``."""

from __future__ import annotations

from typing import TYPE_CHECKING

from content_digest import digest_text

if TYPE_CHECKING:
    from pathlib import Path


class Edits:
    """The files matching ``patterns`` (globs of the worktree, ``**`` included) and whether they changed since the last baseline.

    A change is reported once it has held still for one more poll, so an editor's write-then-rename or a build that touches many
    files restarts the service once, after the burst.
    """

    def __init__(self, root: Path, patterns: tuple[str, ...]) -> None:
        self._root = root
        self._patterns = patterns
        self._seen = self._fingerprint()
        self._moving = False

    def rebase(self) -> None:
        """Take the files as they are now as the baseline: whatever changed before this moment is consumed."""
        self._seen = self._fingerprint()
        self._moving = False

    def settled(self) -> bool:
        """True once, when the watched files differ from the baseline and did not change since the previous call."""
        now = self._fingerprint()
        if now != self._seen:
            self._seen = now
            self._moving = True
            return False
        if self._moving:
            self._moving = False
            return True
        return False

    def _fingerprint(self) -> str:
        lines = []
        for pattern in self._patterns:
            for path in sorted(self._root.glob(pattern)):
                try:
                    stat = path.stat()
                except FileNotFoundError:
                    lines.append(f"{path}\0gone")  # removed between the listing and the stat: a change like any other
                else:
                    lines.append(f"{path}\0{stat.st_mtime_ns}\0{stat.st_size}")
        return digest_text("\n".join(lines), length=32)
