from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

import pytest
from blueprint.scratch_root import CLONE_PREFIX, GATE_PREFIX, SNAPSHOT_PREFIX, UNOWNED_AFTER, scratch_root


@pytest.mark.parametrize("prefix", [CLONE_PREFIX, SNAPSHOT_PREFIX])
def test_bulk_scratch_leaves_the_system_temp_for_a_disk_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, prefix: str) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(Path("/", "tmp")))
    with scratch_root(prefix, home=tmp_path) as root:
        assert Path(root).parent == tmp_path / ".cache" / "blueprint-scratch"
        assert Path(root).is_dir()
    assert not Path(root).exists()


@pytest.mark.parametrize("prefix", [GATE_PREFIX, CLONE_PREFIX, SNAPSHOT_PREFIX])
def test_a_chosen_temp_directory_is_respected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, prefix: str) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    with scratch_root(prefix, home=tmp_path) as root:
        assert Path(root).parent == tmp_path


def test_test_temp_stays_in_the_system_temp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(Path("/", "tmp")))
    with scratch_root(home=tmp_path) as root:
        assert Path(root).parent == Path("/", "tmp")


def test_gate_sweeps_abandoned_bulk_folders_in_both_locations(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    cache = tmp_path / ".cache" / "blueprint-scratch"
    cache.mkdir(parents=True)
    abandoned = [tmp_path / f"{CLONE_PREFIX}old", cache / f"{SNAPSHOT_PREFIX}old"]
    for path in abandoned:
        path.mkdir()
        old = time.time() - UNOWNED_AFTER - 60
        os.utime(path, (old, old))
    with scratch_root(home=tmp_path):
        assert all(not path.exists() for path in abandoned)
