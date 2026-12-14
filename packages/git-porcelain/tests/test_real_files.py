"""File listings require complete records and preserve literal bytes."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from contract_support import needs_raw_names

from git_porcelain import GitUnavailable, RealRepo
from git_porcelain.real_files import ls_files
from git_porcelain.testing import apply_hermetic_env, git

if TYPE_CHECKING:
    from collections.abc import Callable


@pytest.mark.parametrize("listing", [b"? file", b"? file\0? file\0", b"? fi\0? \0? le\0"], ids=["truncated", "duplicate", "nul"])
def test_ls_files_refuses_malformed_listings(tmp_path: Path, git_process: Callable[..., None], listing: bytes) -> None:
    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(argv, 0, listing, b"")

    git_process(process)
    with pytest.raises(GitUnavailable):
        ls_files(tmp_path, ambient=dict(os.environ), scope="untracked")


@pytest.mark.parametrize("scope", ["tracked", "untracked", "ignored", "all"])
def test_ls_files_preserves_distinct_literal_names(tmp_path: Path, git_process: Callable[..., None], scope: str) -> None:
    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        paths = [b"folder/raw\xff", b"folder/raw\xfe", b"tab\tline\n"]
        prefix = b"H 100644 " + b"a" * 40 + b" 0\t" if scope in {"tracked", "all"} else b"? "
        return subprocess.CompletedProcess(argv, 0, b"".join(prefix + path + b"\0" for path in paths), b"")

    git_process(process)
    assert ls_files(tmp_path, ambient=dict(os.environ), scope=scope) == ["folder/raw\udcfe", "folder/raw\udcff", "tab\tline\n"]


@pytest.mark.parametrize("listing", [b"? \0", b"? /\0", b"? /file\0", b"? a//b\0", b"? a\0? a/b\0", b"? a/b\0? a\0"])
def test_ls_files_refuses_invalid_paths(tmp_path: Path, git_process: Callable[..., None], listing: bytes) -> None:
    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(argv, 0, listing, b"")

    git_process(process)
    with pytest.raises(GitUnavailable):
        ls_files(tmp_path, ambient=dict(os.environ), scope="untracked")


@needs_raw_names
def test_ls_files_accepts_relative_checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    apply_hermetic_env(monkeypatch)
    root = tmp_path / "project"
    root.mkdir()
    git(root, "init", "-q")
    (root / "raw\udcff").write_bytes(b"tracked")
    git(root, "add", ".")
    monkeypatch.chdir(tmp_path)
    assert ls_files(Path("project"), ambient=dict(os.environ)) == ["raw\udcff"]


@pytest.mark.parametrize(
    ("scope", "expected"),
    [("tracked", ["raw\udcff"]), ("untracked", ["new"]), ("ignored", ["cache.ignored"]), ("all", ["cache.ignored", "new", "raw\udcff"])],
)
@needs_raw_names
def test_ls_files_paths_join_to_the_invocation_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scope: str, expected: list[str]
) -> None:
    apply_hermetic_env(monkeypatch)
    git(tmp_path, "init", "-q")
    (tmp_path / ".gitignore").write_text("*.ignored\n")
    subdir = tmp_path / "src"
    subdir.mkdir()
    (subdir / "raw\udcff").write_bytes(b"tracked")
    git(tmp_path, "add", ".")
    (subdir / "new").write_bytes(b"untracked")
    (subdir / "cache.ignored").write_bytes(b"ignored")
    paths = ls_files(subdir, ambient=dict(os.environ), scope=scope)
    assert paths == expected
    assert all((subdir / path).is_file() for path in paths)


@pytest.mark.parametrize("reverse", [False, True])
def test_ls_files_all_keeps_file_directory_replacements(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reverse: bool) -> None:
    apply_hermetic_env(monkeypatch)
    git(tmp_path, "init", "-q")
    folder = tmp_path / "a"
    if reverse:
        folder.mkdir()
        (folder / "b").write_bytes(b"indexed")
    else:
        folder.write_bytes(b"indexed")
    git(tmp_path, "add", ".")
    if reverse:
        (folder / "b").unlink()
        folder.rmdir()
        folder.write_bytes(b"untracked")
    else:
        folder.unlink()
        folder.mkdir()
        (folder / "b").write_bytes(b"untracked")
    assert ls_files(tmp_path, ambient=dict(os.environ), scope="all") == ["a", "a/b"]


@pytest.mark.parametrize("path", ["../x", "a/./x", ".git/x", "a/../x", "a/.git/x", ".", "..", ".git"])
def test_ls_files_refuses_forbidden_index_components(tmp_path: Path, git_process: Callable[..., None], path: str) -> None:
    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(argv, 0, ("? " + path + "\0").encode(), b"")

    git_process(process)
    with pytest.raises(GitUnavailable):
        ls_files(tmp_path, ambient=dict(os.environ), scope="untracked")


def test_ls_files_tracked_keeps_conflict_stage_ancestors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    apply_hermetic_env(monkeypatch)
    git(tmp_path, "init", "-q")
    repo = RealRepo(tmp_path, ambient=dict(os.environ))
    oid = repo.run(tmp_path, "hash-object", "-w", "--stdin", stdin="blob").out.strip()
    repo.run(tmp_path, "update-index", "--index-info", stdin=f"100644 {oid} 1\ta\n100644 {oid} 2\ta/b\n")
    assert ls_files(tmp_path, ambient=dict(os.environ)) == ["a", "a/b"]


@pytest.mark.parametrize("listing", [b"? unrelated\0", b"? a/b\0H 100644 " + b"a" * 40 + b" 0\ta\0"])
def test_tracked_listing_refuses_worktree_sources(tmp_path: Path, git_process: Callable[..., None], listing: bytes) -> None:
    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(argv, 0, listing, b"")

    git_process(process)
    with pytest.raises(GitUnavailable):
        ls_files(tmp_path, ambient=dict(os.environ), scope="tracked")


@pytest.mark.parametrize("scope", ["tracked", "all", "untracked", "ignored"])
@pytest.mark.parametrize("tag", ["R", "C", "K"])
def test_file_listing_refuses_tags_not_requested(tmp_path: Path, git_process: Callable[..., None], scope: str, tag: str) -> None:
    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(argv, 0, f"{tag} 100644 {'a' * 40} 0\ta\0".encode(), b"")

    git_process(process)
    with pytest.raises(GitUnavailable):
        ls_files(tmp_path, ambient=dict(os.environ), scope=scope)


@pytest.mark.parametrize(("tag", "stage"), [("H", "0"), ("M", "2")])
@pytest.mark.parametrize("path", ["a", "a/"])
@pytest.mark.parametrize("reverse", [False, True])
def test_file_listing_refuses_exact_cross_source_duplicates(
    tmp_path: Path, git_process: Callable[..., None], tag: str, stage: str, path: str, *, reverse: bool
) -> None:
    records = [f"? {path}\0", f"{tag} 100644 {'a' * 40} {stage}\ta\0"]
    listing = "".join(reversed(records) if reverse else records).encode()

    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(argv, 0, listing, b"")

    git_process(process)
    with pytest.raises(GitUnavailable):
        ls_files(tmp_path, ambient=dict(os.environ), scope="all")


@pytest.mark.parametrize("scope", ["tracked", "all"])
def test_file_listing_refuses_index_directory_modes(tmp_path: Path, git_process: Callable[..., None], scope: str) -> None:
    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        oid = "a" * 40
        return subprocess.CompletedProcess(argv, 0, f"H 040000 {oid} 0\ta\0H 100644 {oid} 0\ta/b\0".encode(), b"")

    git_process(process)
    with pytest.raises(GitUnavailable):
        ls_files(tmp_path, ambient=dict(os.environ), scope=scope)


@pytest.mark.parametrize("scope", ["tracked", "all", "untracked", "ignored"])
def test_file_listing_does_not_require_deduplicate(tmp_path: Path, git_process: Callable[..., None], scope: str) -> None:
    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        if "--deduplicate" in argv:
            return subprocess.CompletedProcess(argv, 129, b"", b"unknown option: deduplicate")
        listing = f"H 100644 {'a' * 40} 0\ta\0" if "--cached" in argv else "? a\0" if "-t" in argv else "a\0"
        return subprocess.CompletedProcess(argv, 0, listing.encode(), b"")

    git_process(process)
    assert ls_files(tmp_path, ambient=dict(os.environ), scope=scope) == ["a"]
