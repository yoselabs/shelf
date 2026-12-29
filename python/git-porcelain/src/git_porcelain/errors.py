from __future__ import annotations

from git_porcelain.diagnostic_output import redact_output
from git_porcelain.git_messages import (
    AMBIGUOUS_REVISION,
    BRANCH_EXISTS,
    CANNOT_CHANGE_DIR,
    DIRTY_TREE,
    INDEX_LOCK,
    MERGE_NOT_MERGEABLE,
    MISSING_REVISION,
    NO_BRANCH_NAMED,
    NOT_A_REPO_HERE,
    NOT_A_REPO_MOUNT,
    NOT_A_REPO_PATH,
    NOT_FAST_FORWARD,
    PINNED,
    REF_LOCK,
    REF_RACE,
    REF_STALE,
    TAG_EXISTS,
)


class GitError(Exception):
    def __init__(self, message: str, *, retryable: bool = False, hint: str | None = None, output: str = "") -> None:
        super().__init__(redact_output(message))
        self.retryable = retryable
        self.hint = hint
        self.output = redact_output(output)


class GitUnavailable(GitError):
    def __init__(self, message: str, *, retryable: bool = False, hint: str | None = None, output: str | None = None) -> None:
        super().__init__(message, retryable=retryable, hint=hint)
        self.output = redact_output(message if output is None else output)

    @property
    def tail(self) -> str:
        return str(self)[-600:]


class MissingRevision(GitUnavailable):
    pass


class NotRegularFile(GitError):
    def __init__(self, path: str, revision: str, commit: str, mode: str) -> None:
        super().__init__(f"{path!r} is not a regular file (mode {mode}) at requested revision {revision!r} (commit {commit})")
        self.path = path
        self.revision = revision
        self.commit = commit
        self.mode = mode


class MissingRemote(GitUnavailable):
    pass


class GitReadFailure(GitUnavailable):
    def __init__(
        self, message: str, *, retryable: bool = False, hint: str | None = None, output: str | None = None, push_output: str = ""
    ) -> None:
        super().__init__(message, retryable=retryable, hint=hint, output=output)
        self.push_output = redact_output(push_output)


class GitTimeout(GitUnavailable):
    def __init__(self, message: str, *, retryable: bool = False, hint: str | None = None, output: str = "") -> None:
        super().__init__(message, retryable=retryable, hint=hint, output=output)


class DirtyTree(GitUnavailable):
    pass


class BranchExists(GitUnavailable):
    pass


class TagExists(GitUnavailable):
    pass


class NotFastForward(GitUnavailable):
    pass


class NotARepo(GitUnavailable):
    pass


class WorktreeRemoveRefused(GitUnavailable):
    def __init__(self, reason: str, *, code: int = 128, hint_line: str | None = None) -> None:
        message = f"git worktree remove exited {code}: {reason}"
        if hint_line and hint_line != reason:
            message += " | " + hint_line
        super().__init__(message)
        self.reason = reason


class PushRefused(GitError):
    pass


class NotAWorktree(WorktreeRemoveRefused):
    pass


class IndexLocked(GitUnavailable):
    pass


class RefRace(GitUnavailable):
    pass


class BranchPinned(GitUnavailable):
    def __init__(self, message: str, holder: str, *, retryable: bool = False, hint: str | None = None, output: str | None = None) -> None:
        super().__init__(message, retryable=retryable, hint=hint, output=output)
        self.holder = holder


class UnmergedPaths(GitUnavailable):
    def __init__(self, message: str, paths: tuple[str, ...], *, output: str | None = None) -> None:
        super().__init__(message, output=output)
        self.paths = paths


class EmbeddedRepositories(GitUnavailable):
    def __init__(self, message: str, paths: tuple[str, ...], *, output: str | None = None) -> None:
        super().__init__(message, output=output)
        self.paths = paths


class IgnoredFilesWouldBeOverwritten(GitUnavailable):
    def __init__(self, message: str, paths: tuple[str, ...], *, output: str | None = None) -> None:
        super().__init__(message, output=output)
        self.paths = paths


def operation_failure(stderr: str) -> type[GitUnavailable]:
    if TAG_EXISTS.search(stderr):
        return TagExists
    if NOT_FAST_FORWARD.search(stderr):
        return NotFastForward
    return GitUnavailable


def failure(
    message: str, stderr: str, code: int, *, retryable: bool = False, hint: str | None = None, output: str | None = None
) -> GitUnavailable:
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    tail = next((line for line in lines if line.startswith(("fatal:", "error:"))), lines[-1] if lines else "")
    kind = operation_failure(stderr)
    if INDEX_LOCK.search(stderr):
        kind, retryable = IndexLocked, True
    elif match := PINNED.search(stderr):
        return BranchPinned(message, match.group(1).strip(), hint=hint, output=output)
    elif DIRTY_TREE.search(stderr):
        kind = DirtyTree
    elif BRANCH_EXISTS.search(stderr):
        kind = BranchExists
    elif NO_BRANCH_NAMED.search(stderr):
        kind = MissingRevision
    elif REF_STALE.search(stderr) or REF_RACE.search(stderr):
        kind = RefRace
        retryable = REF_LOCK.search(stderr) is not None and REF_STALE.search(stderr) is None
    elif code == 128:
        if (
            NOT_A_REPO_HERE.fullmatch(tail)
            or NOT_A_REPO_MOUNT.fullmatch(tail)
            or CANNOT_CHANGE_DIR.fullmatch(tail)
            or NOT_A_REPO_PATH.match(tail)
        ):
            kind = NotARepo
        elif MISSING_REVISION.fullmatch(tail) or AMBIGUOUS_REVISION.fullmatch(tail):
            kind = MissingRevision
    if MERGE_NOT_MERGEABLE.search(stderr):
        kind = MissingRevision
    return kind(message, retryable=retryable, hint=hint, output=output)


__all__ = [
    "BranchExists",
    "BranchPinned",
    "DirtyTree",
    "EmbeddedRepositories",
    "GitError",
    "GitReadFailure",
    "GitTimeout",
    "GitUnavailable",
    "IgnoredFilesWouldBeOverwritten",
    "IndexLocked",
    "MissingRemote",
    "MissingRevision",
    "NotARepo",
    "NotFastForward",
    "NotRegularFile",
    "RefRace",
    "TagExists",
    "UnmergedPaths",
    "WorktreeRemoveRefused",
    "failure",
    "some",
]


def some[T](value: T | None) -> T:
    if value is None:
        msg = "internal: an expected value is missing"
        raise GitUnavailable(msg)
    return value
