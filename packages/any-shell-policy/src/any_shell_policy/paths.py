"""Candidate path operands, excluding search expressions and printed text."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from any_shell_policy.excluded import strip_excluded

if TYPE_CHECKING:
    from collections.abc import Sequence

_REDIRECT = re.compile(r"\d*(?:&>>?|>\||>&|<&|<>|>>?|<)(.*)")
_PATTERN_OPTS = frozenset({"-e", "--regexp", "-f", "--file"})
_VALUE_OPTS = _PATTERN_OPTS | {
    "-A",
    "-B",
    "-C",
    "-m",
    "--max-count",
    "-g",
    "--glob",
    "--iglob",
    "--exclude",
    "--exclude-dir",
    "--exclude-from",
}


def search_paths(words: Sequence[str]) -> tuple[str, ...]:
    """Search operands, retaining pattern-file reads and dropping search expressions."""
    paths: list[str] = []
    pattern = False
    option = ""
    positional = False
    for word in words:
        if option:
            if option in {"-f", "--file", "--exclude-from"}:
                paths.append(word)
            pattern = pattern or option in _PATTERN_OPTS
            option = ""
        elif word == "--" and not positional:
            positional = True
        elif not positional and word in _VALUE_OPTS:
            option = word
        elif not positional and word.startswith(("--regexp=", "-e")):
            pattern = True
        elif not positional and word.startswith(("--file=", "-f")):
            paths.append(word[2:] if word.startswith("-f") else word.partition("=")[2])
            pattern = True
        elif not positional and word.startswith("--exclude-from="):
            paths.append(word.partition("=")[2])
        elif positional or not word.startswith("-"):
            if pattern:
                paths.append(word)
            pattern = True
    return tuple(paths)


def path_arguments(name: str, words: Sequence[str], redirects: Sequence[str]) -> tuple[str, ...]:
    args = strip_excluded(words[1:])
    if name in {"echo", "printf"}:
        args = ()
    elif name in {"rg", "grep", "egrep", "fgrep"}:
        args = search_paths(words[1:])
    targets: list[str] = []
    for redirect in redirects:
        if redirect.lstrip("0123456789").startswith("<<"):
            continue
        match = _REDIRECT.fullmatch(redirect)
        if match:
            targets.append(match[1])
    return (*args, *targets)
