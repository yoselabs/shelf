from __future__ import annotations

from collections import deque
from pathlib import Path

from any_dev.repo import repo_root

DIR = Path(".cache") / "dev"


class Layout:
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
        if self.dir.is_dir():
            self.touched.touch()


def tail_lines(path: Path, count: int) -> list[str]:
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:  # lossy-ok: display
            return [line.rstrip("\n") for line in deque(handle, maxlen=count)]
    except FileNotFoundError:
        return []
