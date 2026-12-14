"""Manifest snapshots refuse filesystem substitutions before consuming bytes."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest
from blueprint import migration_snapshot
from blueprint.migration_snapshot import PrepareError, read_snapshot

if TYPE_CHECKING:
    from pathlib import Path


def test_symlink_swapped_in_at_open_is_not_followed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "pyproject.toml"
    outside = tmp_path / "outside.toml"
    path.write_bytes(b"# original\n")
    outside.write_bytes(b"# outside\n")
    open_file = os.open

    def swapped_open(filename, flags, mode=0o777, *, dir_fd=None):
        if filename == "pyproject.toml":
            path.unlink()
            path.symlink_to(outside)
        return open_file(filename, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(migration_snapshot.os, "open", swapped_open)
    with pytest.raises(PrepareError, match="cannot read migration path"):
        read_snapshot(tmp_path, "pyproject.toml")
    assert outside.read_bytes() == b"# outside\n"


@pytest.mark.parametrize("shape", ["hardlink", "fifo", "symlink-ancestor"])
def test_snapshot_refuses_linked_or_non_regular_paths(tmp_path: Path, shape: str) -> None:
    path = tmp_path / "pyproject.toml"
    filename = "pyproject.toml"
    if shape == "fifo":
        os.mkfifo(path)
    else:
        path.write_bytes(b"# manifest\n")
        if shape == "hardlink":
            os.link(path, tmp_path / "alias")
        else:
            (tmp_path / "linked").symlink_to(tmp_path, target_is_directory=True)
            filename = "linked/pyproject.toml"
    with pytest.raises(PrepareError, match=r"hardlink|regular|ancestor"):
        read_snapshot(tmp_path, filename)


@pytest.mark.parametrize("failure", ["directory", "fdopen"])
def test_failed_snapshot_open_closes_every_descriptor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str) -> None:
    path = tmp_path / "pyproject.toml"
    if failure == "directory":
        path.mkdir()
    else:
        path.write_bytes(b"# manifest\n")

        def refused_fdopen(*args: object, **kwargs: object) -> None:
            message = "fdopen refused"
            raise OSError(message)

        monkeypatch.setattr(migration_snapshot.os, "fdopen", refused_fdopen)
    opened: list[int] = []
    original_open = os.open

    def tracked_open(filename, flags, mode=0o777, *, dir_fd=None):
        descriptor = original_open(filename, flags, mode, dir_fd=dir_fd)
        opened.append(descriptor)
        return descriptor

    monkeypatch.setattr(migration_snapshot.os, "open", tracked_open)
    try:
        with pytest.raises(PrepareError, match=r"regular|fdopen refused"):
            read_snapshot(tmp_path, "pyproject.toml")
        for descriptor in opened:
            with pytest.raises(OSError, match="Bad file descriptor"):
                os.fstat(descriptor)
    finally:
        for descriptor in opened:
            try:
                os.fstat(descriptor)
            except OSError:
                continue
            os.close(descriptor)
