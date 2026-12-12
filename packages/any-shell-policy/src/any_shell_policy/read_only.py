"""Classify shell commands as known writes, unknown programs or known reading forms."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from any_shell_policy.git import git_problem, git_write
from any_shell_policy.parse import MAX_DEPTH, parse
from any_shell_policy.readers import sed_print_only, unsafe_options
from any_shell_policy.regions import shell_text

if TYPE_CHECKING:
    from any_shell_policy.command import Command

_READ = frozenset(
    {
        "cat",
        "read",
        "head",
        "tail",
        "wc",
        "ls",
        "rg",
        "grep",
        "egrep",
        "fgrep",
        "find",
        "sed",
        "sort",
        "uniq",
        "cut",
        "tr",
        "diff",
        "nl",
        "file",
        "stat",
        "pwd",
        "echo",
        "jq",
        "tree",
        "du",
        "basename",
        "dirname",
        "realpath",
        "which",
        "true",
        "false",
        "test",
        "[",
        "cd",
        "git",
    }
)
_WRITE = frozenset({"rm", "mv", "cp", "tee", "touch", "mkdir", "rmdir", "install", "chmod", "chown", "truncate", "ln", "dd"})
_FIND_RUNS = frozenset({"-exec", "-execdir", "-ok", "-okdir", "-delete", "-fprint", "-fprintf", "-fls"})


@dataclass(frozen=True)
class ReadOnlyCheck:
    """fatal: recognized write/unsupported syntax; unclassified: unknown programs; ok: known reads.

    `words` lists distinct unknown program names in encounter order. A later fatal finding takes
    precedence over earlier unknown programs. This text heuristic cannot prove a command is safe.
    """

    kind: Literal["fatal", "unclassified", "ok"]
    detail: str = ""
    words: tuple[str, ...] = ()


def _problem(cmd: Command) -> str | None:
    name, args = cmd.name, cmd.words[1:]
    if cmd.output_redirects or any(r in {"<", ">"} for r in cmd.redirects):
        return "output redirection or command substitution"
    if name in _WRITE:
        return f"`{name}` is not a reading command"
    if name == "find" and set(args) & _FIND_RUNS:
        return "find may not run or delete"
    if name == "sed" and not sed_print_only(args):
        return "sed only allows inline print scripts"
    if unsafe_options(name, args):
        return f"{name} option may execute a program or write a file"
    return git_problem(cmd.words) if name == "git" else None


def _check(text: str, depth: int) -> ReadOnlyCheck:
    if depth > MAX_DEPTH:
        return ReadOnlyCheck("fatal", "shell nesting limit exceeded")
    regions = shell_text(text)
    if regions is None:
        return ReadOnlyCheck("fatal", "unparsable command")
    if regions.writes:
        return ReadOnlyCheck("fatal", "output redirection or command substitution")
    unknown: list[str] = []
    for body in regions.substitutions:
        check = _check(body, depth + 1)
        if check.kind == "fatal":
            return check
        unknown.extend(word for word in check.words if word not in unknown)
    return _check_commands(regions.text, unknown)


def _check_commands(text: str, unknown: list[str]) -> ReadOnlyCheck:
    if why := git_write(text):
        return ReadOnlyCheck("fatal", why)
    commands = parse(text)
    if commands is None:
        return ReadOnlyCheck("fatal", "unparsable command")
    for cmd in commands:
        if why := _problem(cmd):
            return ReadOnlyCheck("fatal", why)
        if cmd.name and cmd.name not in _READ and cmd.name not in unknown:
            unknown.append(cmd.name)
    if unknown:
        return ReadOnlyCheck("unclassified", f"`{unknown[0]}` is not a reading command", tuple(unknown))
    return ReadOnlyCheck("ok")


def read_only_check(text: str) -> ReadOnlyCheck:
    """Classify executable shell regions recursively; the caller decides how findings affect execution."""
    return _check(text, 0)
