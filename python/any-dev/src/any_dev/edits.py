from __future__ import annotations

from typing import TYPE_CHECKING

from content_digest import digest_text

if TYPE_CHECKING:
    from pathlib import Path


class Edits:
    def __init__(self, root: Path, patterns: tuple[str, ...]) -> None:
        self._root = root
        self._patterns = patterns
        self._seen = self._fingerprint()
        self._moving = False

    def rebase(self) -> None:
        self._seen = self._fingerprint()
        self._moving = False

    def settled(self) -> bool:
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
                    lines.append(f"{path}\0gone")
                else:
                    lines.append(f"{path}\0{stat.st_mtime_ns}\0{stat.st_size}")
        return digest_text("\n".join(lines), length=32)
