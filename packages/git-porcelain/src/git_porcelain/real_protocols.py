from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from git_porcelain.api import Repo, Worktree

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

    from git_porcelain.identity import Identity
    from git_porcelain.real_done import Done

__all__ = ["RunningRepo", "RunningWorktree"]


class RunningRepo(Repo, Protocol):
    path: Path
    who: Identity | None
    memoize: bool
    remote_timeout: float
    sleep: Callable[[float], None]
    refs_seen: dict[object, tuple[object, object]]
    snapshots: dict[str, tuple[object, object]]

    def run(
        self,
        cwd: Path,
        *args: str,
        pin: bool = True,
        stdin: str | None = None,
        env: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> Done: ...

    def try_run(
        self,
        cwd: Path,
        *args: str,
        pin: bool = True,
        stdin: str | None = None,
        env: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> Done: ...

    def git_dir(self, checkout: Path) -> Path | None: ...

    def memo[T](self, key: object, compute: Callable[[], T]) -> T: ...

    def memo_until_write[T](self, key: object, compute: Callable[[], T]) -> T: ...

    def invalidate(self) -> None: ...

    def worktree(self, path: Path) -> RunningWorktree: ...


class RunningWorktree(Worktree, Protocol):
    @property
    def repo(self) -> RunningRepo: ...

    def run(self, *args: str, pin: bool = True, stdin: str | None = None, env: Mapping[str, str] | None = None) -> Done: ...

    def try_run(self, *args: str, pin: bool = True, stdin: str | None = None, env: Mapping[str, str] | None = None) -> Done: ...
