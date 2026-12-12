"""Quote-aware shell command parsing and a first-block-wins rule runner, for guards over tool calls.

Not a security boundary: see CONTRACT.md for what `parse` does not see.
"""

from any_shell_policy.command import Command
from any_shell_policy.excluded import strip_excluded
from any_shell_policy.git import git_write
from any_shell_policy.judge import Rule, Verdict, judge
from any_shell_policy.parse import has_write_syntax, parse
from any_shell_policy.read_only import ReadOnlyCheck, read_only_check
from any_shell_policy.regions import ShellText, shell_text

__all__ = [
    "Command",
    "ReadOnlyCheck",
    "Rule",
    "ShellText",
    "Verdict",
    "git_write",
    "has_write_syntax",
    "judge",
    "parse",
    "read_only_check",
    "shell_text",
    "strip_excluded",
]
