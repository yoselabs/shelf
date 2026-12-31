from __future__ import annotations

import hashlib
import subprocess
from contextlib import contextmanager
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence
    from contextlib import AbstractContextManager
    from pathlib import Path


class Repo(Protocol):
    def tree(self, commit: str, paths: Sequence[str] = ()) -> str: ...

    def merge_base(self, tip: str, main: str) -> str: ...

    def checkout(self, commit: str) -> AbstractContextManager[Path]: ...


class GitRepo:
    def __init__(self, root: Path, scratch: Path, main: str = "main") -> None:
        self.root = root
        self.scratch = scratch
        self.main = main

    def _git(self, *args: str) -> str:
        done = subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True, check=False)
        if done.returncode != 0:
            msg = f"git {' '.join(args)} failed: {done.stderr.strip()}"
            raise RuntimeError(msg)
        return done.stdout.strip()

    def tree(self, commit: str, paths: Sequence[str] = ()) -> str:
        if not paths:
            return self._git("rev-parse", f"{commit}^{{tree}}")
        parts = []
        for path in paths:
            listing = subprocess.run(
                ["git", "-C", str(self.root), "ls-tree", "-r", commit, "--", path],
                capture_output=True,
                text=True,
                check=False,
            )
            parts.append(listing.stdout)
        return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()

    def merge_base(self, tip: str, main: str | None = None) -> str:
        return self._git("merge-base", tip, main or self.main)

    @contextmanager
    def checkout(self, commit: str) -> Generator[Path]:
        self.scratch.mkdir(parents=True, exist_ok=True)
        target = self.scratch / f"proof-{commit[:12]}"
        self._git("worktree", "add", "--detach", "--force", str(target), commit)
        try:
            yield target
        finally:
            subprocess.run(
                ["git", "-C", str(self.root), "worktree", "remove", "--force", str(target)],
                capture_output=True,
                check=False,
            )
