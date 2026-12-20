"""Where a worktree's session keeps its files: ``<worktree>/.cache/dev/``, the same in every repo."""

from __future__ import annotations

from collections import deque
from pathlib import Path

from any_dev.repo import repo_root

DIR = Path(".cache") / "dev"


class Layout:
    """The paths of one worktree's session; nothing is created until something writes."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.repo = repo_root(self.root)
        self.dir = self.root / DIR
        self.lock = self.dir / "session.lock"
        self.record = self.dir / "session.json"
        self.logs = self.dir / "logs"
        self.requests = self.dir / "requests"
        self.touched = self.dir / "touched"
        self.supervisor_log = self.dir / "supervisor.log"

    def log(self, name: str) -> Path:
        return self.logs / f"{name}.log"

    def touch(self) -> None:
        """Mark the session as used now; the idle clock of the supervisor restarts. A no-op where no session folder exists."""
        if self.dir.is_dir():
            self.touched.touch()


def tail_lines(path: Path, count: int) -> list[str]:
    """The last ``count`` lines of ``path``; empty when it is missing."""
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:  # lossy-ok: display: the tail of a log is shown to a person
            return [line.rstrip("\n") for line in deque(handle, maxlen=count)]
    except FileNotFoundError:
        return []
