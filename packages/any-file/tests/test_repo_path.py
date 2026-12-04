"""Repo-path safety (moved from task-loop's answer-contract path rule)."""

from __future__ import annotations

import pytest
from any_file import AnyFileError, RepoPathCause, UnsafeRepoPathError, dot_git, repo_path, unsafe_path


@pytest.mark.parametrize("name", [".git", ".GIT", ".gitignore", ".G\u200bit", ".gi\ufefft", ".git\u202ehooks"])
def test_dot_git_sees_through_case_and_format_characters(name: str) -> None:
    assert dot_git(name)


@pytest.mark.parametrize("name", ["git", "a.git", "gitignore", "digit"])
def test_dot_git_leaves_other_names(name: str) -> None:
    assert not dot_git(name)


def test_dot_github_starts_with_dot_git_and_is_refused() -> None:
    assert dot_git(".github")


def test_a_plain_path_is_returned_unchanged() -> None:
    assert repo_path("docs/x.md", root="docs/", excluded=("docs/adr/",)) == "docs/x.md"
    assert unsafe_path("src/a/b.py") is None


@pytest.mark.parametrize(
    ("path", "kwargs", "cause"),
    [
        ("a" * 256, {}, RepoPathCause.TOO_LONG),
        ("\u00e9" * 128, {}, RepoPathCause.TOO_LONG),
        ("a\0b", {}, RepoPathCause.FORBIDDEN_CHARACTER),
        ("a\nb", {}, RepoPathCause.FORBIDDEN_CHARACTER),
        ("a\\b", {}, RepoPathCause.FORBIDDEN_CHARACTER),
        ("src/x.md", {"root": "docs/"}, RepoPathCause.OUTSIDE_ROOT),
        ("docs/adr/1.md", {"root": "docs/", "excluded": ("docs/adr/",)}, RepoPathCause.EXCLUDED),
        ("DOCS/ADR/1.md", {"root": "DOCS/", "excluded": ("docs/adr/",)}, RepoPathCause.EXCLUDED),
        ("docs/", {"root": "docs/"}, RepoPathCause.NO_FILE_NAME),
        ("", {}, RepoPathCause.NO_FILE_NAME),
        ("/abs", {}, RepoPathCause.BAD_PART),
        ("a//b", {}, RepoPathCause.BAD_PART),
        ("a/../b", {}, RepoPathCause.BAD_PART),
        ("./a", {}, RepoPathCause.BAD_PART),
        ("dir/", {}, RepoPathCause.BAD_PART),
        ("a/.git/config", {}, RepoPathCause.DOT_GIT),
        (".GITmodules", {}, RepoPathCause.DOT_GIT),
        ("a/.g\u200bit/x", {}, RepoPathCause.DOT_GIT),
    ],
)
def test_each_refusal_names_its_cause(path: str, kwargs: dict[str, object], cause: RepoPathCause) -> None:
    assert unsafe_path(path, **kwargs) is cause  # type: ignore[arg-type]
    with pytest.raises(UnsafeRepoPathError) as caught:
        repo_path(path, **kwargs)  # type: ignore[arg-type]
    assert caught.value.why is cause
    assert caught.value.value == path
    assert repr(path) in str(caught.value)
    assert cause.value in str(caught.value)
    assert isinstance(caught.value, AnyFileError)


def test_max_bytes_is_the_callers_to_set() -> None:
    assert unsafe_path("abcdef", max_bytes=5) is RepoPathCause.TOO_LONG
    assert unsafe_path("abcde", max_bytes=5) is None
