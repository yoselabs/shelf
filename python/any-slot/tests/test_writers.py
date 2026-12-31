from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
from typing import TYPE_CHECKING

import pytest

from any_slot.writers import Writers

if TYPE_CHECKING:
    from pathlib import Path

NAP = (sys.executable, "-c", "import time; time.sleep(30)")


@pytest.fixture
def sleeper() -> subprocess.Popen[bytes]:
    return subprocess.Popen(NAP, start_new_session=True)


def _end(child: subprocess.Popen[bytes]) -> None:
    os.killpg(child.pid, signal.SIGKILL)
    child.wait()


def _row(slot: Path) -> list[str]:
    return (slot.parent / f"{slot.name}.writers").read_text(encoding="utf-8").splitlines()[-1].split(" ", 2)


def test_a_group_noted_by_one_process_is_seen_alive_by_another(tmp_path: Path, sleeper: subprocess.Popen[bytes]) -> None:
    slot = tmp_path / "slot-1"
    slot.mkdir()
    note = "import sys, pathlib\nfrom any_slot.writers import Writers\nWriters().note(pathlib.Path(sys.argv[1]), int(sys.argv[2]))\n"
    try:
        subprocess.run((sys.executable, "-c", note, str(slot), str(sleeper.pid)), check=True)
        assert Writers().alive(slot) == (sleeper.pid,)
    finally:
        _end(sleeper)
    assert Writers().alive(slot) == ()


def test_a_row_noted_without_a_start_time_is_kept_while_the_group_lives(tmp_path: Path, sleeper: subprocess.Popen[bytes]) -> None:
    writers = Writers()
    slot = tmp_path / "slot-1"
    slot.mkdir()
    try:
        writers.note(slot, sleeper.pid)
        boot = _row(slot)[1]
        (tmp_path / "slot-1.writers").write_text(f"{sleeper.pid} {boot} ?\n", encoding="utf-8")
        assert writers.alive(slot) == (sleeper.pid,)
    finally:
        _end(sleeper)
    assert writers.alive(slot) == ()


def test_a_row_whose_start_time_differs_is_a_reused_number_and_is_not_alive(tmp_path: Path, sleeper: subprocess.Popen[bytes]) -> None:
    writers = Writers()
    slot = tmp_path / "slot-1"
    slot.mkdir()
    try:
        writers.note(slot, sleeper.pid)
        boot = _row(slot)[1]
        (tmp_path / "slot-1.writers").write_text(f"{sleeper.pid} {boot} 1\n", encoding="utf-8")
        assert writers.alive(slot) == ()
    finally:
        _end(sleeper)


def test_a_row_of_another_boot_is_dropped_and_an_unknown_boot_is_kept(tmp_path: Path, sleeper: subprocess.Popen[bytes]) -> None:
    writers = Writers()
    slot = tmp_path / "slot-1"
    slot.mkdir()
    try:
        writers.note(slot, sleeper.pid)
        born = _row(slot)[2]
        (tmp_path / "slot-1.writers").write_text(f"{sleeper.pid} ? {born}\n", encoding="utf-8")
        assert writers.alive(slot) == (sleeper.pid,)
        (tmp_path / "slot-1.writers").write_text(f"{sleeper.pid} another-boot {born}\n", encoding="utf-8")
        assert writers.alive(slot) == ()
    finally:
        _end(sleeper)


def test_groups_noted_at_the_same_time_are_all_remembered(tmp_path: Path) -> None:
    writers = Writers()
    slot = tmp_path / "slot-1"
    slot.mkdir()
    children = [subprocess.Popen(NAP, start_new_session=True) for _ in range(8)]
    try:
        threads = [threading.Thread(target=writers.note, args=(slot, child.pid)) for child in children]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert set(writers.alive(slot)) == {child.pid for child in children}
    finally:
        for child in children:
            _end(child)


def test_forgetting_a_group_removes_only_that_row(tmp_path: Path, sleeper: subprocess.Popen[bytes]) -> None:
    writers = Writers()
    slot = tmp_path / "slot-1"
    slot.mkdir()
    other = subprocess.Popen(NAP, start_new_session=True)
    try:
        writers.note(slot, sleeper.pid)
        writers.note(slot, other.pid)
        writers.forget(slot, sleeper.pid)
        assert writers.alive(slot) == (other.pid,)
    finally:
        _end(sleeper)
        _end(other)


def test_stopping_kills_the_noted_group_and_forgets_it(tmp_path: Path, sleeper: subprocess.Popen[bytes]) -> None:
    writers = Writers()
    slot = tmp_path / "slot-1"
    slot.mkdir()
    writers.note(slot, sleeper.pid)
    assert sleeper.pid in writers.stop(slot)
    sleeper.wait(timeout=10)
    assert writers.holders(slot) == []


def test_a_process_standing_in_the_slot_is_found_without_any_registry_and_stopped(tmp_path: Path) -> None:
    slot = tmp_path / "slot-1"
    slot.mkdir()
    child = subprocess.Popen(NAP, cwd=slot, start_new_session=True)
    writers = Writers()
    try:
        assert child.pid in writers.strays(slot)
        assert child.pid in writers.stop(slot)
        child.wait(timeout=10)
    finally:
        if child.poll() is None:
            _end(child)
    assert writers.strays(slot) == ()


def test_a_process_whose_directory_cannot_be_read_is_reported_not_hidden(tmp_path: Path) -> None:
    fake = tmp_path / "proc"
    (fake / "self").mkdir(parents=True)
    slot = tmp_path / "slot-1"
    slot.mkdir()
    scan = Writers(proc_root=fake).scan(slot)
    assert scan.found == ()
    assert os.getpid() in scan.unreadable
