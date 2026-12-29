from __future__ import annotations

import posixpath
import re
import shlex
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

from any_shell_policy.paths import path_arguments

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh"})


def _opts(names: str) -> frozenset[str]:
    return frozenset(names.split())


WRAPPERS: Mapping[str, tuple[frozenset[str], int]] = MappingProxyType(
    {
        "sudo": (_opts("-u -g -h -p -C -D -R -T -U -r -t --user --group --host --prompt --chdir --role --type"), 0),
        "doas": (_opts("-u -C"), 0),
        "env": (_opts("-u -C -S --unset --chdir --split-string"), 0),
        "exec": (_opts("-a"), 0),
        "nohup": (_opts(""), 0),
        "time": (_opts("-f -o --format --output"), 0),
        "command": (_opts(""), 0),
        "builtin": (_opts(""), 0),
        "xargs": (_opts("-n -I -P -L -s -d -E -a -J --max-args --max-procs --delimiter --arg-file"), 0),
        "nice": (_opts("-n --adjustment"), 0),
        "ionice": (_opts("-c -n -p --class --classdata"), 0),
        "timeout": (_opts("-s -k --signal --kill-after"), 1),
        "setsid": (_opts(""), 0),
        "stdbuf": (_opts("-i -o -e"), 0),
    }
)

_ASSIGN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\+?=")
_ASSIGNING = frozenset({"env", "sudo", "doas"})
_OUTPUT_OP_RE = re.compile(r"\d*(?:&>|>|<>)")


def name_of(word: str) -> str:
    return posixpath.basename(word)


def is_assign(word: str) -> bool:
    return _ASSIGN_RE.match(word) is not None


def strip_wrappers(argv: Sequence[str], wrappers: Mapping[str, tuple[frozenset[str], int]] = WRAPPERS) -> tuple[str, ...]:
    return _unwrap(argv, wrappers)[0]


def _time_output(words: tuple[str, ...], i: int) -> tuple[str, int] | None:
    word = words[i]
    if word.startswith("--output="):
        return word.partition("=")[2], 1
    if word == "--output":
        target = ""
    elif word.startswith("-") and not word.startswith("--") and "o" in word:
        options = word[1:].split("f", 1)[0]
        if "o" not in options:
            return None
        target = word.partition("o")[2]
    else:
        return None
    return (target, 1) if target else (words[i + 1] if i + 1 < len(words) else "", 2)


def _wrapper_output(name: str, words: tuple[str, ...], i: int) -> tuple[str, int] | None:
    if name == "sudo" and words[i] in {"-e", "--edit"}:
        return (words[i + 1] if i + 1 < len(words) else ""), 2
    return _time_output(words, i) if name == "time" else None


def _unwrap(argv: Sequence[str], wrappers: Mapping[str, tuple[frozenset[str], int]]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    words = tuple(argv)
    outputs: list[str] = []
    i = 0
    while i < len(words) and name_of(words[i]) in wrappers:
        name = name_of(words[i])
        if name == "command" and _queries_program(words[i + 1 :]):
            break
        takes_value, positionals = wrappers[name]
        if name == "nohup":
            outputs.append(">nohup.out")
        i += 1
        while i < len(words):
            word = words[i]
            if word == "--":
                i += 1
                break
            if name in _ASSIGNING and is_assign(word):
                i += 1
            elif name == "env" and (script := _split_string(words, i)) is not None:
                words, i = ("env", *script[0], *words[script[1] :]), -1
                break
            elif word.startswith("-") and len(word) > 1:
                output = _wrapper_output(name, words, i)
                if output is not None:
                    outputs.append(">" + output[0])
                    i += output[1]
                    if name == "sudo":
                        return (), (*outputs, *(">" + target for target in words[i:]))
                else:
                    i += 2 if word in takes_value else 1
            else:
                break
        i = 0 if i < 0 else i + positionals
    return words[i:], tuple(outputs)


def _queries_program(words: tuple[str, ...]) -> bool:
    for word in words:
        if word == "--" or not word.startswith("-"):
            break
        if not word.startswith("--") and any(c in word for c in "vV"):
            return True
    return False


def _split_string(words: tuple[str, ...], i: int) -> tuple[tuple[str, ...], int] | None:
    word = words[i]
    if word in ("-S", "--split-string"):
        value, after = (words[i + 1], i + 2) if i + 1 < len(words) else ("", i + 1)
    elif word.startswith("--split-string="):
        value, after = word.partition("=")[2], i + 1
    elif word.startswith("-S") and not word.startswith("--"):
        value, after = word[2:], i + 1
    else:
        return None
    try:
        return tuple(shlex.split(value)), after
    except ValueError:
        return (value,), after


@dataclass(frozen=True)
class Command:
    argv: tuple[str, ...] = ()
    assigns: tuple[str, ...] = ()
    redirects: tuple[str, ...] = ()
    stdin: str | None = None

    @property
    def words(self) -> tuple[str, ...]:
        return strip_wrappers(self.argv)

    @property
    def name(self) -> str:
        words = self.words
        return name_of(words[0]) if words else ""

    @property
    def output_redirects(self) -> tuple[str, ...]:
        return tuple(r for r in self.redirects if _OUTPUT_OP_RE.match(r)) + _unwrap(self.argv, WRAPPERS)[1]

    @property
    def path_arguments(self) -> tuple[str, ...]:
        return path_arguments(self.name, self.words, self.redirects + _unwrap(self.argv, WRAPPERS)[1])
