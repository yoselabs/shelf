"""Capture refuses malformed index listings before writing a tree."""

from __future__ import annotations

import os
import subprocess
from typing import TYPE_CHECKING

import pytest

from git_porcelain import GitUnavailable, RealRepo, Sha
from git_porcelain.real_capture import _entries, _gitlinks
from git_porcelain.real_parse import LsFile, parse_ls_files

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


@pytest.mark.parametrize("reader", ["entries", "gitlinks", "unmerged"])
@pytest.mark.parametrize(
    "listing",
    [
        f"M 100644 {'a' * 40} 1\tfile",
        f"M 100644 {'a' * 40} 1\tfile\0" * 2,
        f"M 100644 {'a' * 40} 1\tfi\0le\0",
        f"M 100600 {'a' * 40} 1\tfile\0",
    ],
    ids=["truncated", "duplicate", "nul", "mode"],
)
def test_capture_refuses_malformed_listings(tmp_path: Path, git_process: Callable[..., None], reader: str, listing: str) -> None:
    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        raw = listing.encode() if "ls-files" in argv else b"sha1\n"
        return subprocess.CompletedProcess(argv, 0, raw, b"")

    git_process(process)
    wt = RealRepo(tmp_path, ambient=dict(os.environ)).worktree(tmp_path)
    with pytest.raises(GitUnavailable, match=r"malformed|incomplete"):
        if reader == "entries":
            _entries(wt, "ls-files")
        elif reader == "gitlinks":
            _gitlinks(wt, None)
        else:
            wt.capture()


@pytest.mark.parametrize("width", [40, 64])
def test_staged_listings_preserve_modes_stages_and_literal_names(width: int) -> None:
    oid = "a" * width
    name = "nested\udcfe/odd\t\n\udcff"
    listing = "".join(f"M {mode} {oid} {stage}\t{name}\0" for mode, stage in [("100644", "1"), ("100755", "2"), ("120000", "3")])
    assert parse_ls_files(listing, {"M"}, oid) == [
        LsFile("M", name, mode, Sha(oid), stage) for mode, stage in [("100644", "1"), ("100755", "2"), ("120000", "3")]
    ]


@pytest.mark.parametrize("width", [40, 64])
@pytest.mark.parametrize(
    "listing",
    [
        "H 100644 {other} 0\tfile\0",
        "H 100644 {oid} 4\tfile\0",
        "H 100644 {oid} 0\t\0",
        "H 100644 {oid} 0\tparent//file\0",
        "H 100644 {oid} 0\tfile\0" + "H 100644 {oid} 0\tfile/child\0",
        "H 100644 {oid} 0\tfile/child\0" + "H 100644 {oid} 0\tfile\0",
    ],
)
def test_staged_listings_refuse_invalid_entries(width: int, listing: str) -> None:
    oid = "a" * width
    with pytest.raises(GitUnavailable):
        parse_ls_files(listing.format(oid=oid, other="b" * (64 if width == 40 else 40)), {"H"}, oid)


def test_gitlinks_preserve_non_utf8_names(tmp_path: Path, git_process: Callable[..., None]) -> None:
    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        raw = f"H 160000 {'a' * 64} 0\t".encode() + b"nested\xff\0" if "ls-files" in argv else b"sha256\n"
        return subprocess.CompletedProcess(argv, 0, raw, b"")

    git_process(process)
    assert _gitlinks(RealRepo(tmp_path, ambient=dict(os.environ)).worktree(tmp_path), None) == {"nested\udcff"}


@pytest.mark.parametrize("width", [40, 64])
@pytest.mark.parametrize("stages", [("0", "2"), ("2", "0")])
def test_staged_listings_refuse_resolved_and_unresolved_paths(width: int, stages: tuple[str, str]) -> None:
    oid = "a" * width
    with pytest.raises(GitUnavailable, match="stage"):
        parse_ls_files("".join(f"{'H' if stage == '0' else 'M'} 100644 {oid} {stage}\tx\0" for stage in stages), {"H", "M"}, oid)


def test_capture_refuses_stage_zero_in_unmerged_output(tmp_path: Path, git_process: Callable[..., None]) -> None:
    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        raw = f"H 100644 {'a' * 40} 0\tx\0".encode() if "ls-files" in argv else b"sha1\n"
        return subprocess.CompletedProcess(argv, 0, raw, b"")

    git_process(process)
    with pytest.raises(GitUnavailable, match="malformed"):
        RealRepo(tmp_path, ambient=dict(os.environ)).worktree(tmp_path).capture()


@pytest.mark.parametrize("width", [40, 64])
@pytest.mark.parametrize("path", ["../x", "a/./x", ".git/x", "a/../x", "a/.git/x", ".", "..", ".git"])
def test_staged_listings_refuse_forbidden_index_components(width: int, path: str) -> None:
    oid = "a" * width
    with pytest.raises(GitUnavailable):
        parse_ls_files(f"H 100644 {oid} 0\t{path}\0", {"H"}, oid)


@pytest.mark.parametrize("width", [40, 64])
@pytest.mark.parametrize("mode", ["040000", "40000"])
def test_staged_listing_refuses_directory_modes_without_sparse(width: int, mode: str) -> None:
    oid = "a" * width
    with pytest.raises(GitUnavailable):
        parse_ls_files(f"H {mode} {oid} 0\ta\0" + f"H 100644 {oid} 0\ta/b\0", {"H"}, oid)
