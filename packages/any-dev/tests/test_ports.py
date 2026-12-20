"""preferred_port: pure, stable across processes, inside the range no ephemeral bind reaches."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from any_dev import BASE, SPAN, preferred_port

_CASES = [
    ("/work/fda-docs-agent", "/work/fda-docs-agent/.claude/worktrees/intelligent-cray", "web"),
    ("/work/fda-docs-agent", "/work/fda-docs-agent/.claude/worktrees/intelligent-cray", "api"),
    ("/work/fda-docs-agent", "/work/fda-docs-agent", "web"),
    ("", "", ""),
]


@pytest.mark.parametrize(("repo", "worktree", "role"), _CASES)
def test_the_preferred_port_is_inside_the_dev_range(repo: str, worktree: str, role: str) -> None:
    assert BASE <= preferred_port(repo, worktree, role) < BASE + SPAN


def test_the_preferred_port_is_the_same_in_another_process_with_another_hash_seed() -> None:
    """The reason hashlib is used: the builtin hash() differs per process, which would move every url on every start."""
    script = f"from any_dev import preferred_port; print(*(preferred_port(*case) for case in {_CASES!r}))"
    out = subprocess.run(
        [sys.executable, "-c", script], env={"PYTHONHASHSEED": "random", "PATH": ""}, capture_output=True, text=True, timeout=60, check=True
    )
    assert [int(n) for n in out.stdout.split()] == [preferred_port(*case) for case in _CASES]


def test_the_preferred_port_has_a_pinned_value() -> None:
    """A golden value: changing the key layout or the hash moves every worktree's url, so it is a contract change."""
    assert preferred_port("/work/repo", "/work/repo/wt", "web") == 28500


def test_each_part_of_the_key_counts() -> None:
    base = preferred_port("/a", "/b", "web")
    assert {base, preferred_port("/a2", "/b", "web"), preferred_port("/a", "/b2", "web"), preferred_port("/a", "/b", "api")} != {base}
    assert preferred_port("ab", "c", "web") != preferred_port("a", "bc", "web")


def test_a_path_object_and_its_text_give_one_number() -> None:
    assert preferred_port(Path("/a"), Path("/b"), "web") == preferred_port("/a", "/b", "web")


@pytest.mark.parametrize("bad", ["a\0b"])
def test_a_nul_in_any_part_is_refused(bad: str) -> None:
    for parts in ((bad, "w", "r"), ("r", bad, "r"), ("r", "w", bad)):
        with pytest.raises(ValueError, match="NUL"):
            preferred_port(*parts)
