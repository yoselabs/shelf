"""Path safety: the text rules (carried verbatim from the factory that found them) and the checkout walk."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from git_porcelain import dot_git, unsafe_checkout_file, unsafe_repo_path


@pytest.mark.parametrize(
    "path",
    [".git/config", ".GIT/config", "a/.gitmodules", ".g​it/config", ".‮git", ".﻿git", "a/.GiT", ".github/x"],
)
def test_dot_git_names_are_unsafe_whatever_their_case_or_format_characters(path: str) -> None:
    assert unsafe_repo_path(path) == "dot-git name"


@pytest.mark.parametrize(
    ("path", "why"),
    [
        ("", "empty path"),
        ("/etc/passwd", "absolute path"),
        ("a/../b", "empty, . or .. component"),
        ("a//b", "empty, . or .. component"),
        ("./a", "empty, . or .. component"),
        ("a\nb", "NUL, newline or backslash in path"),
        ("a\\b", "NUL, newline or backslash in path"),
        ("a\0b", "NUL, newline or backslash in path"),
        ("x" * 256, "path over 255 bytes"),
        ("é" * 128, "path over 255 bytes"),
    ],
)
def test_the_text_rules(path: str, why: str) -> None:
    assert unsafe_repo_path(path) == why


def test_ordinary_paths_are_safe() -> None:
    assert [unsafe_repo_path(p) for p in ("a.txt", "src/pkg/mod.py", "x" * 255, "docs/.hidden")] == [None] * 4
    assert dot_git(".gitignore") and not dot_git("gitignore")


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
    got = {p: unsafe_checkout_file(tmp_path, p, file_cap=50) for p in ("dir/ok.txt", "run.sh", "big.txt", "link", "linked/ok.txt", "gone.txt", "dir")}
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
    assert unsafe_checkout_file(tmp_path, "exe.sh", file_cap=9, baseline=baseline) == "baseline mode is 100755, only 100644 files may be changed"
    assert unsafe_checkout_file(tmp_path, "mod", file_cap=9, baseline=baseline) == "baseline mode is 160000, only 100644 files may be changed"
    assert unsafe_checkout_file(tmp_path, "f/inner.txt", file_cap=9, baseline=baseline) == "a folder of the path is a file in the baseline"
