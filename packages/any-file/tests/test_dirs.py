"""Emptying and privatizing a directory an untrusted program wrote in (moved from task-loop's slot environment)."""

from __future__ import annotations

import stat
from typing import TYPE_CHECKING

import pytest
from any_file import PathEscapeError, UnsafeEmptyError, empty_dir, ensure_private_dir

if TYPE_CHECKING:
    from pathlib import Path


def test_empty_dir_removes_entries_and_keeps_the_directory(tmp_path: Path) -> None:
    scratch = tmp_path / "scratch"
    (scratch / "deep" / "er").mkdir(parents=True)
    (scratch / "deep" / "er" / "f").write_text("x")
    (scratch / "top").write_text("y")
    assert empty_dir(scratch, within=tmp_path) == ()
    assert scratch.is_dir()
    assert list(scratch.iterdir()) == []


def test_empty_dir_of_a_missing_directory_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        empty_dir(tmp_path / "gone", within=tmp_path)


def test_a_link_inside_is_unlinked_never_followed(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep").write_text("precious")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    (scratch / "dirlink").symlink_to(outside, target_is_directory=True)
    (scratch / "filelink").symlink_to(outside / "keep")
    assert empty_dir(scratch, within=tmp_path) == ()
    assert list(scratch.iterdir()) == []
    assert (outside / "keep").read_text() == "precious"


def test_an_unreadable_directory_and_a_read_only_parent_are_made_writable(tmp_path: Path) -> None:
    scratch = tmp_path / "scratch"
    (scratch / "locked" / "inner").mkdir(parents=True)
    (scratch / "locked" / "inner" / "f").write_text("x")
    (scratch / "ro").mkdir()
    (scratch / "ro" / "f").write_text("y")
    (scratch / "locked").chmod(0)
    (scratch / "ro").chmod(0o500)
    assert empty_dir(scratch, within=tmp_path) == ()
    assert list(scratch.iterdir()) == []


def test_a_path_outside_within_is_refused_and_untouched(tmp_path: Path) -> None:
    other = tmp_path / "other"
    other.mkdir()
    (other / "f").write_text("x")
    inside = tmp_path / "inside"
    inside.mkdir()
    with pytest.raises(PathEscapeError):
        empty_dir(other, within=inside)
    assert (other / "f").exists()


def test_a_link_or_file_given_as_the_directory_is_refused(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    (real / "f").write_text("x")
    (tmp_path / "link").symlink_to(real, target_is_directory=True)
    (tmp_path / "file").write_text("z")
    for bad in ("link", "file"):
        with pytest.raises(UnsafeEmptyError):
            empty_dir(tmp_path / bad, within=tmp_path)
    assert (real / "f").exists()


def test_ensure_private_dir_creates_0700_with_parents(tmp_path: Path) -> None:
    made = tmp_path / "a" / "b"
    ensure_private_dir(made)
    assert stat.S_IMODE(made.stat().st_mode) == 0o700


def test_ensure_private_dir_repairs_a_mode_an_agent_changed(tmp_path: Path) -> None:
    (tmp_path / "d").mkdir()
    (tmp_path / "d").chmod(0o500)
    ensure_private_dir(tmp_path / "d")
    assert stat.S_IMODE((tmp_path / "d").stat().st_mode) == 0o700


def test_ensure_private_dir_refuses_a_link_and_a_file(tmp_path: Path) -> None:
    (tmp_path / "real").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "real")
    (tmp_path / "file").write_text("x")
    for bad in ("link", "file"):
        with pytest.raises(OSError):
            ensure_private_dir(tmp_path / bad)
