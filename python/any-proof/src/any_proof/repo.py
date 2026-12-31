from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING, Protocol

from content_digest import digest_text
from stream_proc import completed_text

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence
    from contextlib import AbstractContextManager
    from pathlib import Path


class Repo(Protocol):
    def tree(self, commit: str, paths: Sequence[str] = ()) -> str: ...

    def merge_base(self, tip: str, main: str) -> str: ...

    def checkout(self, commit: str) -> AbstractContextManager[Path]: ...


GIT_SECONDS = 120


class GitError(RuntimeError):
    pass


class GitRepo:
    def __init__(self, root: Path, scratch: Path, main: str = "main") -> None:
        self.root = root
        self.scratch = scratch
        self.main = main

    def _run(self, *args: str, check: bool = True) -> str:
        done = completed_text(["git", "-C", str(self.root), *args], timeout=GIT_SECONDS, check=False, capture_output=True)
        if check and done.returncode != 0:
            msg = f"git {' '.join(args)} failed: {(done.stderr or '').strip()}"
            raise GitError(msg)
        return (done.stdout or "").strip()

    def rev_parse(self, ref: str) -> str:
        return self._run("rev-parse", ref)

    def tree(self, commit: str, paths: Sequence[str] = ()) -> str:
        if not paths:
            return self._run("rev-parse", f"{commit}^{{tree}}")
        return digest_text("\n".join(self._run("ls-tree", "-r", commit, "--", path, check=False) for path in paths), length=64)

    def merge_base(self, tip: str, main: str | None = None) -> str:
        return self._run("merge-base", tip, main or self.main)

    @contextmanager
    def checkout(self, commit: str) -> Generator[Path]:
        self.scratch.mkdir(parents=True, exist_ok=True)
        target = self.scratch / f"proof-{commit[:12]}"
        self._run("worktree", "add", "--detach", "--force", str(target), commit)
        try:
            yield target
        finally:
            self._run("worktree", "remove", "--force", str(target), check=False)
