from __future__ import annotations

from typing import TYPE_CHECKING

from git_porcelain import real_checkout, real_observe, real_write
from git_porcelain.api import CommandResult
from git_porcelain.real_command import command

if TYPE_CHECKING:
    from git_porcelain.api import Sha
    from git_porcelain.real_protocols import RunningWorktree


def rebase(wt: RunningWorktree, base: str, *, update_refs: bool | None) -> CommandResult:
    target = real_checkout.resolve_commit(wt, base)
    config = [] if update_refs is None else ["-c", f"rebase.updateRefs={str(update_refs).lower()}"]
    return command(wt, [*config, "rebase", "-q", target])


def continue_rebase(wt: RunningWorktree) -> CommandResult:
    return command(wt, ["-c", "core.editor=true", "rebase", "--continue"])


def resolve_and_continue(wt: RunningWorktree) -> CommandResult:
    files = real_observe.unmerged(wt)
    if any(real_write.has_markers(wt.path / path) for path in files):
        return CommandResult(ok=False, output="conflict markers remain")
    if files:
        done = wt.try_run("--literal-pathspecs", "add", "-A", "--pathspec-from-file=-", "--pathspec-file-nul", stdin="\0".join(files))
        wt.repo.invalidate()
        if done.rc:
            return CommandResult(ok=False, output=done.output)
    return command(wt, ["-c", "core.editor=true", "rebase", "--continue"])


def abort_rebase(wt: RunningWorktree, *, restore_to: Sha | None) -> CommandResult:
    target = real_checkout.resolve_commit(wt, str(restore_to)) if restore_to is not None else None
    result = CommandResult(ok=True, output="")
    if real_observe.rebasing(wt):
        result = command(wt, ["rebase", "--abort"])
    if result.ok and target is not None:
        result = command(wt, ["reset", "--hard", target])
    return result
