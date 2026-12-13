"""Path safety: the text rules (carried verbatim from the factory that found them) and the checkout walk."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path

import pytest

from git_porcelain import dot_git, unsafe_checkout_deletion, unsafe_checkout_file, unsafe_repo_path

_VECTORS = tomllib.loads((Path(__file__).resolve().parents[3] / "test-vectors/repo_paths.toml").read_text(encoding="utf-8"))


@pytest.mark.parametrize(("path", "accepted"), [(p, True) for p in _VECTORS["accepted"]] + [(p, False) for p in _VECTORS["rejected"]])
def test_repository_inspection_paths(path: str, accepted: bool) -> None:
    assert (unsafe_repo_path(path) is None) is accepted


@pytest.mark.parametrize(("path", "why"), [(v["path"], v["git_porcelain"]) for v in _VECTORS["refusals"]])
def test_inspection_refusal_names_the_rule(path: str, why: str) -> None:
    assert unsafe_repo_path(path) == why


@pytest.mark.parametrize(
    "path",
    [".git/config", ".GIT/config", ".g\u200bit/config", ".\u202egit", ".\ufeffgit", "a/.GiT"],
)
def test_dot_git_names_are_unsafe_whatever_their_case_or_format_characters(path: str) -> None:
    assert unsafe_repo_path(path) == "dot-git name"


@pytest.mark.parametrize(
    ("path", "why"),
    [
        ("", "empty path"),
        ("/etc/passwd", "POSIX absolute path"),
        ("a/../b", ".. component"),
        ("a//b", "empty or . component"),
        ("./a", "empty or . component"),
        ("a\nb", "NUL, newline or backslash in path"),
        ("a\\b", "NUL, newline or backslash in path"),
        ("a\0b", "NUL, newline or backslash in path"),
        ("x" * 256, "path segment over 255 bytes"),
        ("é" * 128, "path segment over 255 bytes"),
    ],
)
def test_the_text_rules(path: str, why: str) -> None:
    assert unsafe_repo_path(path) == why


def test_ordinary_paths_are_safe() -> None:
    assert [unsafe_repo_path(p) for p in ("a.txt", "src/pkg/mod.py", "x" * 255, "docs/.hidden")] == [None] * 4
    assert not dot_git(".gitignore") and not dot_git("gitignore")


@pytest.mark.parametrize("path", [".github/x", ".gitignore", "a/.gitmodules", ".g\u200bitattributes"])
def test_checkout_keeps_the_dot_git_prefix_restriction(tmp_path: Path, path: str) -> None:
    assert unsafe_checkout_file(tmp_path, path, file_cap=50) == "dot-git name"
    assert unsafe_checkout_deletion(tmp_path, path, baseline={path: ("100644", "s")}) == "dot-git name"


def _tree(root: Path) -> None:
    (root / "dir").mkdir()
    (root / "dir" / "ok.txt").write_text("fine", encoding="utf-8")
    (root / "run.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    (root / "run.sh").chmod(0o755)
    (root / "big.txt").write_text("x" * 100, encoding="utf-8")
    (root / "link").symlink_to("dir/ok.txt")
    (root / "linked").symlink_to("dir")


def test_the_checkout_walk_refuses_symlinks_modes_size_and_missing_files(tmp_path: Path) -> None:
    _tree(tmp_path)
    got = {
        p: unsafe_checkout_file(tmp_path, p, file_cap=50)
        for p in ("dir/ok.txt", "run.sh", "big.txt", "link", "linked/ok.txt", "gone.txt", "dir")
    }
    assert got == {
        "dir/ok.txt": None,
        "run.sh": "file has an execute bit",
        "big.txt": "file is 100 bytes, over the limit of 50",
        "link": "file is a symlink",
        "linked/ok.txt": "folder 'linked' is a symlink",
        "gone.txt": "file is missing or unreadable",
        "dir": "not a plain file",
    }
    assert unsafe_checkout_file(tmp_path, ".git/x", file_cap=50) == "dot-git name"  # the text rules run first


@pytest.mark.skipif(os.name != "posix", reason="a FIFO needs POSIX")
def test_a_special_file_is_not_a_plain_file(tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "pipe")
    assert unsafe_checkout_file(tmp_path, "pipe", file_cap=50) == "not a plain file"


def test_the_baseline_may_only_be_plain_files_replaced_by_plain_files(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("x", encoding="utf-8")
    baseline = {"a.txt": ("100644", "s"), "exe.sh": ("100755", "s"), "mod": ("160000", "s"), "f": ("100644", "s")}
    assert unsafe_checkout_file(tmp_path, "a.txt", file_cap=9, baseline=baseline) is None
    assert (
        unsafe_checkout_file(tmp_path, "exe.sh", file_cap=9, baseline=baseline)
        == "baseline mode is 100755, only 100644 files may be changed"
    )
    assert (
        unsafe_checkout_file(tmp_path, "mod", file_cap=9, baseline=baseline) == "baseline mode is 160000, only 100644 files may be changed"
    )
    assert unsafe_checkout_file(tmp_path, "f/inner.txt", file_cap=9, baseline=baseline) == "a folder of the path is a file in the baseline"


def test_a_deletion_is_a_plain_file_of_the_baseline_that_is_gone_from_the_checkout(tmp_path: Path) -> None:
    baseline = {"gone.txt": ("100644", "s"), "kept.txt": ("100644", "s"), "exe.sh": ("100755", "s"), "dir/in.txt": ("100644", "s")}
    (tmp_path / "kept.txt").write_text("x", encoding="utf-8")
    (tmp_path / "real").mkdir()
    (tmp_path / "linked").symlink_to(tmp_path / "real")
    got = {
        p: unsafe_checkout_deletion(tmp_path, p, baseline=baseline)
        for p in ("gone.txt", "kept.txt", "exe.sh", "new.txt", ".git/x", "dir/in.txt")
    }
    assert got == {
        "gone.txt": None,
        "kept.txt": "path is still in the checkout",
        "exe.sh": "baseline mode is 100755, only 100644 files may be changed",
        "new.txt": "path is not in the baseline",
        ".git/x": "dot-git name",
        "dir/in.txt": None,  # the folder is absent: a deletion of everything below it
    }
    assert (
        unsafe_checkout_deletion(tmp_path, "linked/x", baseline={"linked/x": ("100644", "s")}) == "folder 'linked' is not a real directory"
    )
