"""Quoted data stays inert; substitutions and redirects remain observable."""

from __future__ import annotations

import pytest

from any_shell_policy import has_write_syntax, parse, shell_text


@pytest.mark.parametrize(
    ("text", "writes", "substitutions"),
    [
        ('echo "a>b"', False, ()),
        ("echo '$(rm x)'", False, ()),
        ('echo "$(cat f)"', False, ("cat f",)),
        ("echo $(echo $(date))", False, ("echo $(date)",)),
        ("echo `cat f`", False, ("cat f",)),
        ("echo x > out", True, ()),
        ("cat <> file", True, ()),
        ("echo x >/dev/null 2>&1", False, ()),
        ("cat <(ls)", True, ()),
        ("echo x # $(rm x)", False, ()),
        ("echo x;# $(rm x) > out", False, ()),
        ("cat <<EOF\n$(rm x) > out\nEOF", False, ()),
    ],
)
def test_regions(text: str, writes: bool, substitutions: tuple[str, ...]) -> None:
    regions = shell_text(text)
    assert regions is not None
    assert regions.writes is writes
    assert regions.substitutions == substitutions
    assert has_write_syntax(text) is (writes or bool(substitutions))


@pytest.mark.parametrize("text", ["echo $(cat f", 'echo "open', "echo `cat f", "echo $(echo $(echo $(echo $(cat f)))))"])
def test_malformed_or_deep_execution_fails_closed(text: str) -> None:
    assert parse(text) is None


def test_parse_sees_quoted_substitutions_and_retains_heredoc_data() -> None:
    commands = parse('echo "$(rm x)"; cat <<EOF\nbody\nEOF')
    assert commands is not None
    assert [cmd.name for cmd in commands] == ["echo", "cat", "rm"]
    assert commands[1].stdin == "body\n"


@pytest.mark.parametrize(
    ("text", "paths"),
    [
        ("rg -g '*.py' needle src", ("src",)),
        ("rg --glob '*.py' needle src", ("src",)),
        ("rg -g'*.py' needle src", ("src",)),
        ("grep --exclude-from ignored needle src", ("ignored", "src")),
        ("rg -f patterns src", ("patterns", "src")),
        ("grep -e needle -- -file", ("-file",)),
        ("echo data > out", ("out",)),
        ("cat <<EOF\nbody\nEOF", ()),
        ("cat < in > out", ("in", "out")),
    ],
)
def test_candidate_paths_exclude_data(text: str, paths: tuple[str, ...]) -> None:
    commands = parse(text)
    assert commands is not None
    assert commands[0].path_arguments == paths
