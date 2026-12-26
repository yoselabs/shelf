from __future__ import annotations

from typing import TYPE_CHECKING

from git_porcelain.api import DEFAULT_TIMEOUT, CommandResult
from git_porcelain.errors import GitTimeout

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from git_porcelain.real_protocols import RunningWorktree

__all__ = ["command"]


def command(
    wt: RunningWorktree,
    args: Sequence[str],
    *,
    env: Mapping[str, str] | None = None,
    timeout: float | None = None,
    timed_out: str | None = None,
) -> CommandResult:
    try:
        done = wt.repo.try_run(wt.path, *args, env=env, timeout=timeout)
        return CommandResult(ok=done.rc == 0, output=done.output)
    except GitTimeout as exc:
        if exc.output:
            return CommandResult(ok=False, output=exc.output)
        if timed_out is not None and timeout == DEFAULT_TIMEOUT:
            return CommandResult(ok=False, output=timed_out)
        return CommandResult(ok=False, output=str(exc))
    finally:
        wt.repo.invalidate()
