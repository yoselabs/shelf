"""Command options and inline scripts that can execute programs or write files."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

_SED_PRINT = re.compile(r"\s*(?:(?:\d+|\$)(?:,(?:\d+|\$))?)?[pP]\s*(?:;\s*(?:(?:\d+|\$)(?:,(?:\d+|\$))?)?[pP]\s*)*")
_LONG = {
    "sort": ("--compress-program", "--output"),
    "rg": ("--pre", "--pre-glob", "--hostname-bin"),
    "git": ("--open-files-in-pager", "--ext-diff", "--textconv", "--output", "--exec-path"),
    "jq": ("--run-tests", "--in-place", "--library-path", "--from-file"),
    "diff": ("--output",),
}
_SHORT = {"sort": "o", "git": "O", "jq": "Lf"}


def unsafe_options(name: str, args: Sequence[str]) -> bool:
    """Known reader options that write or execute, including long-option abbreviations."""
    for word in args:
        if word == "--":
            break
        option = word.partition("=")[0]
        if option.startswith("--") and any(x.startswith(option) for x in _LONG.get(name, ())):
            return True
        if option.startswith("-") and not option.startswith("--") and any(c in _SHORT.get(name, "") for c in option[1:]):
            return True
    return False


def sed_print_only(args: Sequence[str]) -> bool:
    """Only inline print scripts; external scripts and execution/write commands are refused."""
    scripts: list[str] = []
    i = 0
    while i < len(args):
        word = args[i]
        if word in ("-e", "--expression"):
            i += 1
            if i == len(args):
                return False
            scripts.append(args[i])
        elif word.startswith("--expression="):
            scripts.append(word.partition("=")[2])
        elif word.startswith("-e"):
            scripts.append(word[2:])
        elif word in ("-n", "--quiet", "--silent", "-E", "-r"):
            pass
        elif word.startswith("-"):
            return False
        elif not scripts:
            scripts.append(word)
        i += 1
    return bool(scripts) and all(_SED_PRINT.fullmatch(script) for script in scripts)
