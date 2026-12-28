from __future__ import annotations

import re
from dataclasses import FrozenInstanceError
from unittest.mock import patch

import pytest

from any_path_glob import Glob, GlobError


@pytest.mark.parametrize(
    ("pattern", "path", "expected"),
    [
        ("**/x", "x", True),
        ("**/x", "a/b/x", True),
        ("a/**/b", "a/b", True),
        ("**", "a/b", True),
        ("*", "a/b", False),
        ("?", "/", False),
        ("?", "é", True),
        ("*", "", True),
        ("{a,{b,c}}", "c", True),
        ("a,b", "a,b", True),
        ("a}", "a}", True),
        ("[a-z]", "a", False),
        ("[a-z]", "[a-z]", True),
        ("!a", "!a", True),
        ("a.b", "axb", False),
        ("README", "readme", False),
        ("a", "ba", False),
        ("a", "a\n", False),
        ("", "", True),
        ("", "a", False),
        ("**", "\n", False),
        ("*", "\n", True),
    ],
)
def test_dialect_rules(pattern: str, path: str, *, expected: bool) -> None:
    assert Glob(pattern).matches(path) is expected


@pytest.mark.parametrize("pattern", ["{", "a{b", "{a,{b,c}", "}{"])
def test_unclosed_brace_is_a_glob_error(pattern: str) -> None:
    with pytest.raises(GlobError, match="unclosed"):
        Glob(pattern)


def test_glob_is_frozen_and_retains_its_compiled_pattern() -> None:
    glob = Glob("src/*.py")
    assert glob.pattern == "src/*.py"
    assert glob.regex.match("src/x.py") is not None
    with pytest.raises(FrozenInstanceError):
        glob.__setattr__("pattern", "other")


def test_compilation_is_cached_across_instances_and_matches() -> None:
    with patch("re.compile", wraps=re.compile) as compile_pattern:
        first = Glob("cache-test-unique/**/*.py")
        second = Glob(first.pattern)
        for path in ["cache-test-unique/x.py", "cache-test-unique/a/b.py"]:
            assert first.matches(path)
            assert second.matches(path)
        assert first.regex is second.regex
        compile_pattern.assert_called_once()
