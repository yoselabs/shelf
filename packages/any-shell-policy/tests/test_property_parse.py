"""Property tests: the round trip through shlex.join, quoted separators, and no input raises."""

from __future__ import annotations

import shlex
import signal

from hypothesis import given, settings
from hypothesis import strategies as st

from any_shell_policy import git_write, has_write_syntax, parse, read_only_check, shell_text
from any_shell_policy.git import git_args, git_problem
from any_shell_policy.parse import strip_heredocs
from any_shell_policy.paths import path_arguments, search_paths
from any_shell_policy.readers import sed_print_only

# Any printable word, newlines included; NUL cannot appear in a shell word.
_WORD = st.text(st.characters(blacklist_characters="\x00", blacklist_categories=("Cs",)), min_size=1, max_size=12)
_SYNTAX = {"if", "then", "else", "elif", "do", "while", "until", "!", "{", "}", "for", "select", "case", "done", "fi", "esac"}
_SEPARATORS = ["|", "||", "&&", ";", "&", "\n", "(", ")", "`", "$(", ">", "<", ";;", "#"]


@given(st.lists(_WORD, min_size=1, max_size=6))
def test_parse_of_joined_argv_is_that_argv(argv: list[str]) -> None:
    cmds = parse(shlex.join(argv))
    assert cmds is not None
    assert [c.argv for c in cmds if c.argv] == [tuple(argv)] or _keyword_or_assign_head(argv)


def _keyword_or_assign_head(argv: list[str]) -> bool:
    # A leading `if`, `FOO=1`, `for`... is shell syntax, not an argument, and `eval X` is parsed as the script X:
    # the property is about plain commands.
    return argv[0] in _SYNTAX or "=" in argv[0] or (argv[0] == "eval" and len(argv) > 1)


@given(st.lists(_WORD, min_size=1, max_size=4), st.sampled_from(_SEPARATORS))
def test_a_quoted_separator_never_splits(argv: list[str], sep: str) -> None:
    word = f"x{sep}y"
    cmds = parse(shlex.join(["echo", word, *argv]))
    assert cmds is not None
    assert [c.argv for c in cmds] == [("echo", word, *argv)]
    assert all(not c.redirects for c in cmds)


@given(st.text(max_size=200))
@settings(max_examples=300)
def test_no_input_raises(text: str) -> None:
    parse(text)
    strip_heredocs(text)
    has_write_syntax(text)
    shell_text(text)
    read_only_check(text)


_PIECES = ["a", "'", '"', "\\", " ", "$", "(", ")", "|", ";", "&", "<", ">", "\n", "#", "`", "-c", "sh", "EOF", "<<"]


@given(st.lists(st.sampled_from(_PIECES), max_size=40))
@settings(max_examples=500)
def test_no_shell_shaped_input_raises(parts: list[str]) -> None:
    text = "".join(parts)
    parse(text)
    parse(f"sh -c {shlex.quote(text)}")
    strip_heredocs(text)
    has_write_syntax(text)
    shell_text(text)
    read_only_check(text)


def timed_out(signum: int, frame: object) -> None:
    message = "shell parser did not terminate"
    raise TimeoutError(message)


@given(st.lists(_WORD, max_size=12))
@settings(derandomize=True, max_examples=100)
def test_reader_transforms_terminate_and_keep_operands(words: list[str]) -> None:
    previous = signal.signal(signal.SIGALRM, timed_out)
    signal.setitimer(signal.ITIMER_REAL, 0.1)
    try:
        assert len(git_args(words)) <= len(words)
        assert git_problem(words) is None or isinstance(git_problem(words), str)
        assert isinstance(sed_print_only(words), bool)
        assert len(search_paths(words)) <= len(words)
        assert len(path_arguments("cat", words, ())) <= len(words)
        text = shlex.join(words)
        assert git_write(text) is None or isinstance(git_write(text), str)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
