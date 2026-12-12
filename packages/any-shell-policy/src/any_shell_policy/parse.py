"""Shell text to simple commands, looking through `sh -c`, `eval` and here-documents fed to a shell."""

from __future__ import annotations

import re

from any_shell_policy.command import SHELLS, Command, is_assign, name_of, strip_wrappers
from any_shell_policy.grammar import Grammar
from any_shell_policy.lex import Lexed, Raw, lex
from any_shell_policy.regions import shell_text

MAX_DEPTH = 3  # sh -c nested deeper than this is not looked into: parse returns None (fail closed)

_SHELL_C_RE = re.compile(r"[-+][a-z]*c[a-z]*")
_SHELL_VALUE_OPTS = frozenset({"-o", "+o", "-O", "+O", "--rcfile", "--init-file"})


def _shell_script(words: tuple[str, ...], stdin: str | None) -> str | None:
    """The script a shell run `words` (program first) executes, or None when it runs a file or nothing is known."""
    i = 1
    while i < len(words):
        w = words[i]
        if _SHELL_C_RE.fullmatch(w):
            return words[i + 1] if i + 1 < len(words) else ""
        if w == "--":
            i += 1
            break
        if w in _SHELL_VALUE_OPTS:
            i += 2
        elif w[:1] in "-+" and len(w) > 1:
            i += 1
        else:
            break
    return stdin if i >= len(words) else None


def _command(raw: Raw, grammar: Grammar) -> Command | None:
    words = grammar.words(raw)
    n = next((k for k, w in enumerate(words) if not is_assign(w)), len(words))
    redirects = tuple(f"{op}{target}" if target != "(" else op for op, target in raw.redirects)
    if not words and not redirects:
        return None
    return Command(tuple(words[n:]), tuple(words[:n]), redirects, raw.stdin)


def _commands(lexed: Lexed, depth: int) -> list[Command] | None:
    out: list[Command] = []
    grammar = Grammar()
    for raw in lexed.commands:
        cmd = _command(raw, grammar)
        if cmd is None:
            continue
        words = strip_wrappers(cmd.argv)
        script: str | None = None
        if words and name_of(words[0]) in SHELLS:
            script = _shell_script(words, cmd.stdin)
        elif words and name_of(words[0]) == "eval" and len(words) > 1:
            script = " ".join(words[1:])
        if script is None:
            out.append(cmd)
            continue
        inner = _parse(script, depth + 1)
        if inner is None:
            return None
        if cmd.redirects or cmd.output_redirects:
            out.append(Command(redirects=tuple(dict.fromkeys(cmd.redirects + cmd.output_redirects))))
        out.extend(inner)
    return out


def _parse(text: str, depth: int) -> list[Command] | None:
    if depth > MAX_DEPTH:
        return None
    regions = shell_text(text)
    if regions is None:
        return None
    lexed = lex(regions.text)
    commands = None if lexed is None else _commands(lexed, depth)
    if commands is None:
        return None
    for body in regions.substitutions:
        inner = _parse(body, depth + 1)
        if inner is None:
            return None
        commands.extend(inner)
    return commands


def parse(text: str) -> list[Command] | None:
    """The simple commands in `text`, in order, or None when it cannot be understood.

    Consumes control grammar, looks through shell scripts and executable substitutions, including
    inside double quotes. Outer commands precede substitution commands; substitution output is unknown
    and removed from arguments. Quotes retain literal data, heredoc input remains in `stdin`.
    Unsupported syntax, unclosed regions or execution nesting deeper than 3 returns None. Never raises.
    """
    return _parse(text, 0)


def strip_heredocs(text: str) -> str:
    """`text` without here-document bodies (quote-aware); the text unchanged when it does not lex."""
    lexed = lex(text)
    if lexed is None or not lexed.bodies:
        return text
    out: list[str] = []
    pos = 0
    for start, end in sorted(lexed.bodies):
        out.append(text[pos:start])
        pos = end
    out.append(text[pos:])
    return "".join(out)


def has_write_syntax(text: str) -> bool:
    """Exposed writes, executable substitutions or malformed syntax; quoted literals are data."""
    regions = shell_text(text)
    if regions is None or regions.writes or regions.substitutions:
        return True
    commands = parse(text)
    return commands is None or any(cmd.output_redirects for cmd in commands)
