from __future__ import annotations

import os
import shutil
import tempfile
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.scratch_root import CLONE_PREFIX, GATE_PREFIX, SNAPSHOT_PREFIX, UNOWNED_AFTER, scratch_root

from blueprint import gate_test

if TYPE_CHECKING:
    from collections.abc import Callable

    from blueprint.testing import Repo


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


def _without_an_outer_temp_root(env: dict[str, str]) -> dict[str, str]:
    return {name: value for name, value in env.items() if name != "PYTEST_DEBUG_TEMPROOT"}


def _hold_deletion(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    shim = tmp_path / "held-rm"
    shim.mkdir()
    release = tmp_path / "release"
    real = shutil.which("rm")
    rm = shim / "rm"
    rm.write_text(f'#!/bin/sh\nwhile [ ! -e "{release}" ]; do sleep 0.05; done\nexec "{real}" "$@"\n')
    rm.chmod(0o755)
    monkeypatch.setenv("PATH", f"{shim}{os.pathsep}{os.environ['PATH']}")
    return release


def _until(condition: Callable[[], bool]) -> bool:
    for _ in range(600):
        if condition():
            return True
        threading.Event().wait(0.05)
    return False


def test_the_gate_returns_before_its_temporary_root_is_deleted(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    temp = tmp_path / "system-temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    release = _hold_deletion(tmp_path, monkeypatch)

    def fake(command: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        if stdin is not None:
            (Path(env["PYTEST_DEBUG_TEMPROOT"]) / "a-tmp-path").write_text("x")
        return 0, "tests\t\n"

    env = _without_an_outer_temp_root(repo.env)
    assert gate_test.run(repo.root, whole=False, receipts=None, lease_root=None, pytest_args="", execute=fake, env=env) == 0
    left = list(temp.rglob("a-tmp-path"))
    release.touch()

    assert left
    assert _until(lambda: not list(temp.iterdir()))


def test_deleting_the_temporary_root_touches_nothing_outside_it(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    temp = tmp_path / "system-temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "kept").write_text("x")
    (outside / "kept").chmod(0o400)
    (temp / "blueprint-trash-a-link").symlink_to(outside)
    (temp / "blueprint-gate-anothers-live-root").mkdir()
    left = temp / "blueprint-trash-left-by-a-killed-delete"
    (left / "deep").mkdir(parents=True)

    def fake(command: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        if stdin is not None:
            locked = Path(env["PYTEST_DEBUG_TEMPROOT"]) / "locked"
            locked.mkdir()
            (locked / "way-out").symlink_to(outside)
            locked.chmod(0o500)
        return 0, "tests\t\n"

    env = _without_an_outer_temp_root(repo.env)
    assert gate_test.run(repo.root, whole=False, receipts=None, lease_root=None, pytest_args="", execute=fake, env=env) == 0

    kept = ["blueprint-gate-anothers-live-root", "blueprint-trash-a-link"]
    assert _until(lambda: sorted(p.name for p in temp.iterdir()) == kept)
    assert (outside / "kept").read_text() == "x"
    assert (outside / "kept").stat().st_mode & 0o777 == 0o400
