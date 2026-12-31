from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import threading
from typing import TYPE_CHECKING

import pytest

from any_slot.writers import Writers

if TYPE_CHECKING:
    from pathlib import Path

MAC_PS = "Sun Dec  6 09:03:14 2026\n"
MAC_SYSCTL = "{ sec = 1797000000, usec = 492811 } Thu Dec  3 21:20:00 2026\n"
NOTE = "import sys, pathlib\nfrom any_slot.writers import Writers\nWriters().note(pathlib.Path(sys.argv[1]), int(sys.argv[2]))\n"


@pytest.fixture
def sleeper() -> subprocess.Popen[bytes]:
    return subprocess.Popen(("sleep", "30"), start_new_session=True)


def _end(child: subprocess.Popen[bytes]) -> None:
    os.killpg(child.pid, signal.SIGKILL)
    child.wait()


def _identity(writers: Writers, slot: Path, pid: int) -> tuple[str, str]:
    writers.note(slot, pid)
    line = (slot.parent / f"{slot.name}.writers").read_text(encoding="utf-8").splitlines()[-1]
    _, boot, born = line.split(" ", 2)
    writers.forget(slot, pid)
    return boot, born


def test_a_row_noted_in_another_time_zone_and_language_is_still_the_same_process(tmp_path: Path, sleeper: subprocess.Popen[bytes]) -> None:
    slot = tmp_path / "slot-1"
    slot.mkdir()
    try:
        there = {**os.environ, "TZ": "Asia/Tokyo", "LC_ALL": "C", "LANG": "C"}
        subprocess.run((sys.executable, "-c", NOTE, str(slot), str(sleeper.pid)), check=True, env=there)
        assert Writers().alive(slot) == (sleeper.pid,)
    finally:
        _end(sleeper)
    assert Writers().alive(slot) == ()


def test_the_macos_answers_are_read_and_both_are_asked_in_fixed_terms(tmp_path: Path) -> None:
    asked: list[tuple[str, ...]] = []

    def ask(argv: tuple[str, ...]) -> str:
        asked.append(argv)
        return MAC_SYSCTL if argv[0].endswith("sysctl") else MAC_PS

    writers = Writers(ask=ask, boot_id=tmp_path / "no-proc")
    slot = tmp_path / "slot-1"
    slot.mkdir()
    writers.note(slot, 4242)
    assert (tmp_path / "slot-1.writers").read_text(encoding="utf-8") == "4242 1797000000 1796547794\n"
    assert writers.holders(slot) == [(4242, "1796547794")]
    assert next(argv[0] for argv in asked if argv[0].endswith("sysctl")) == "/usr/sbin/sysctl"


def test_a_row_from_before_start_times_were_fixed_keeps_its_slot_busy_while_the_group_lives(
    tmp_path: Path, sleeper: subprocess.Popen[bytes]
) -> None:
    writers = Writers()
    slot = tmp_path / "slot-1"
    slot.mkdir()
    try:
        boot, _ = _identity(writers, tmp_path / "probe", sleeper.pid)
        (tmp_path / "slot-1.writers").write_text(f"{sleeper.pid} {boot} So 27 Dez 16:03:14 2026\n", encoding="utf-8")
        assert writers.alive(slot) == (sleeper.pid,)
    finally:
        _end(sleeper)
    assert writers.alive(slot) == ()


def test_a_reader_that_cannot_tell_the_boot_still_sees_a_live_process(tmp_path: Path, sleeper: subprocess.Popen[bytes]) -> None:
    slot = tmp_path / "slot-1"
    slot.mkdir()
    try:
        subprocess.run((sys.executable, "-c", NOTE, str(slot), str(sleeper.pid)), check=True)
        blind = Writers(ask=lambda _argv: "", boot_id=tmp_path / "no-proc")
        assert blind.alive(slot) == (sleeper.pid,)
        assert Writers().alive(slot) == (sleeper.pid,)
    finally:
        _end(sleeper)


def test_a_row_noted_without_a_known_boot_is_kept_and_one_of_another_boot_is_dropped(
    tmp_path: Path, sleeper: subprocess.Popen[bytes]
) -> None:
    writers = Writers()
    slot = tmp_path / "slot-1"
    slot.mkdir()
    try:
        _, born = _identity(writers, tmp_path / "probe", sleeper.pid)
        for unknown in ("?", "-"):
            (tmp_path / "slot-1.writers").write_text(f"{sleeper.pid} {unknown} {born}\n", encoding="utf-8")
            assert writers.alive(slot) == (sleeper.pid,)
        (tmp_path / "slot-1.writers").write_text(f"{sleeper.pid} another-boot {born}\n", encoding="utf-8")
        assert writers.alive(slot) == ()
    finally:
        _end(sleeper)


def test_groups_noted_at_the_same_time_are_all_remembered(tmp_path: Path) -> None:
    writers = Writers()
    slot = tmp_path / "slot-1"
    slot.mkdir()
    children = [subprocess.Popen(("sleep", "30"), start_new_session=True) for _ in range(8)]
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


def test_a_group_is_recorded_before_ps_is_asked_about_it(tmp_path: Path, sleeper: subprocess.Popen[bytes]) -> None:
    slot = tmp_path / "slot-1"
    slot.mkdir()
    seen = tmp_path / "seen"
    real = shutil.which("ps")

    def ask(argv: tuple[str, ...]) -> str:
        if argv[0] == "ps" and not seen.exists():
            shutil.copy(tmp_path / "slot-1.writers", seen)
        return subprocess.run((real or "ps", *argv[1:]), check=False, capture_output=True, text=True).stdout if argv[0] == "ps" else ""

    writers = Writers(ask=ask)
    try:
        writers.note(slot, sleeper.pid)
        assert seen.read_text(encoding="utf-8").split()[0] == str(sleeper.pid)
        assert writers.alive(slot) == (sleeper.pid,)
    finally:
        _end(sleeper)


def test_a_process_standing_in_the_slot_is_found_without_any_registry_and_stopped(tmp_path: Path) -> None:
    slot = tmp_path / "slot-1"
    slot.mkdir()
    child = subprocess.Popen(("sleep", "30"), cwd=slot, start_new_session=True)
    writers = Writers()
    try:
        assert child.pid in writers.strays(slot)
        assert child.pid in writers.stop(slot)
        child.wait(timeout=5)
    finally:
        if child.poll() is None:
            _end(child)
    assert writers.strays(slot) == ()
