"""Recognize Git's reading and changing command forms without running Git."""

from __future__ import annotations

from typing import TYPE_CHECKING

from any_shell_policy.parse import parse

if TYPE_CHECKING:
    from collections.abc import Sequence

_READ = frozenset(
    {
        "diff",
        "log",
        "show",
        "status",
        "blame",
        "ls-files",
        "ls-tree",
        "rev-parse",
        "grep",
        "merge-base",
        "cat-file",
        "describe",
        "shortlog",
        "rev-list",
        "branch",
        "stash",
        "tag",
        "worktree",
    }
)
_CHANGING = frozenset({"commit", "push", "checkout", "switch", "merge", "rebase", "reset", "cherry-pick", "revert", "am", "pull"})
_LISTING = (
    "--list",
    "-l",
    "-a",
    "-r",
    "--show-current",
    "-v",
    "-vv",
    "--contains",
    "--merged",
    "--no-merged",
    "--points-at",
    "--format",
    "--sort",
)


def git_args(words: Sequence[str]) -> tuple[str, ...]:
    """Arguments after Git's working-directory, pager and repository options."""
    args = tuple(words[1:])
    while args:
        if args[0] in {"-C", "--git-dir", "--work-tree"}:
            args = args[2:]
        elif args[0] in {"--no-pager", "--paginate"} or args[0].startswith(("--git-dir=", "--work-tree=")):
            args = args[1:]
        else:
            break
    return args


def _changes(args: tuple[str, ...]) -> bool:
    sub, rest = (args[0] if args else ""), args[1:]
    if sub in _CHANGING:
        return True
    if sub == "stash":
        return not (rest and rest[0] in {"list", "show"})
    if sub == "worktree":
        return not (rest and rest[0] == "list")
    return sub in {"branch", "tag"} and bool(
        (rest and not rest[0].startswith("-")) or any(x.startswith("-") and not x.startswith(_LISTING) for x in rest)
    )


def git_write(text: str) -> str | None:
    """First recognized ref/index/worktree-changing Git command; None is not proof of read-only safety.

    Unknown Git commands and malformed shell are outside this narrow detector. Use read_only_check
    for authorization; callers deciding which actors may change Git keep that policy themselves.
    """
    commands = parse(text)
    if commands is None:
        return None
    return next((" ".join(cmd.words[:3]) for cmd in commands if cmd.name == "git" and _changes(git_args(cmd.words))), None)


def git_problem(words: Sequence[str]) -> str | None:
    args = git_args(words)
    sub = args[0] if args else ""
    if sub not in _READ:
        return f"git {sub} is not a reading command"
    if _changes(args):
        return f"git {sub} may only list"
    if any(x.startswith("--output") for x in args):
        return "--output writes a file"
    return None
