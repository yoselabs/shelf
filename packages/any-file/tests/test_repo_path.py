"""Repo-path safety (moved from task-loop's answer-contract path rule)."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest
from any_file import AnyFileError, RepoPathCause, UnsafeRepoPathError, dot_git, repo_path, unsafe_path

_VECTORS = tomllib.loads((Path(__file__).resolve().parents[3] / "test-vectors/repo_paths.toml").read_text(encoding="utf-8"))


@pytest.mark.parametrize(("path", "accepted"), [(p, True) for p in _VECTORS["accepted"]] + [(p, False) for p in _VECTORS["rejected"]])
def test_repository_inspection_paths(path: str, accepted: bool) -> None:
    assert (unsafe_path(path) is None) is accepted
    if accepted:
        assert repo_path(path) == path
    else:
        with pytest.raises(UnsafeRepoPathError):
            repo_path(path)


@pytest.mark.parametrize(("path", "cause", "reason"), [(v["path"], v["any_file"], v["any_file_reason"]) for v in _VECTORS["refusals"]])
def test_inspection_refusal_names_the_rule(path: str, cause: str, reason: str) -> None:
    expected = RepoPathCause[cause]
    assert unsafe_path(path) is expected
    assert expected.value == reason
    with pytest.raises(UnsafeRepoPathError) as caught:
        repo_path(path)
    assert caught.value.why is expected
    assert expected.value in str(caught.value)


@pytest.mark.parametrize("name", [".git", ".GIT", ".G\u200bit", ".gi\ufefft", ".git\u202e"])
def test_dot_git_sees_through_case_and_format_characters(name: str) -> None:
    assert dot_git(name)


@pytest.mark.parametrize("name", ["git", "a.git", "gitignore", "digit", ".gitignore", ".git\u202ehooks"])
def test_dot_git_leaves_other_names(name: str) -> None:
    assert not dot_git(name)


def test_dot_github_is_an_ordinary_directory() -> None:
    assert not dot_git(".github")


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
        ("/abs", {}, RepoPathCause.POSIX_ABSOLUTE),
        ("a//b", {}, RepoPathCause.BAD_PART),
        ("a/../b", {}, RepoPathCause.PARENT_PART),
        ("./a", {}, RepoPathCause.BAD_PART),
        ("dir/", {}, RepoPathCause.BAD_PART),
        ("a/.git/config", {}, RepoPathCause.DOT_GIT),
        (".GIT. ", {}, RepoPathCause.DOT_GIT),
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
    assert repo_path("abcde/abcde", max_bytes=5) == "abcde/abcde"
    assert unsafe_path("abcde/abcdef", max_bytes=5) is RepoPathCause.TOO_LONG
