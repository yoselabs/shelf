"""Heavy steps take a slot of the `heavy` lease: concurrent gates cannot all run their pyrefly or tsc at once; light steps run free."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from typing import TYPE_CHECKING

import pytest
from any_lease import Leases
from gate_runner import inputs
from gate_runner.errors import StoppedError
from gate_runner.gate_lease import HEAVY_ENV, HEAVY_LEASE, heavy_slot

if TYPE_CHECKING:
    from contextlib import AbstractContextManager
    from pathlib import Path

FAKE = "#!/bin/sh\nexit 0\n"


def _slot(root: Path, *, slots: int = 1, env: dict[str, str] | None = None) -> tuple[AbstractContextManager[dict[str, str]], list[str]]:
    said: list[str] = []
    return heavy_slot(root, slots=slots, label="gate in /me", env=env or {}, say=said.append, poll=0.02), said  # type: ignore[return-value]


def test_heavy_names_come_from_the_heavy_table_of_both_files(tmp_path: Path) -> None:
    (tmp_path / ".config/blueprint").mkdir(parents=True)
    (tmp_path / ".config/blueprint/step-inputs.toml").write_text('lint = ["*.py"]\n[heavy]\ntypes = "pyrefly"\n')
    (tmp_path / "gate-inputs.toml").write_text('web = ["web/*"]\n[heavy]\nvitest = "node"\n')
    assert inputs.heavy(tmp_path) == {"types", "vitest"}
    assert "heavy" not in inputs.declared(tmp_path)  # a table is never read as a glob list


def test_no_heavy_table_means_no_heavy_step(tmp_path: Path) -> None:
    assert inputs.heavy(tmp_path) == set()


def test_a_free_slot_is_taken_at_once_and_said_nothing_about(tmp_path: Path) -> None:
    slot, said = _slot(tmp_path)
    with slot("types", threading.Event()) as extra:  # type: ignore[operator]
        assert extra[HEAVY_ENV] == str(os.getpid())
    assert said == []


def test_a_held_slot_is_waited_for_and_the_wait_named(tmp_path: Path) -> None:
    first = Leases(tmp_path).acquire(HEAVY_LEASE, 1, label="gate in /other: types")
    threading.Timer(0.3, first.release).start()
    slot, said = _slot(tmp_path)
    started = time.monotonic()
    with slot("types", threading.Event()):  # type: ignore[operator]
        assert time.monotonic() - started >= 0.25
    assert "waiting for a heavy slot, held by gate in /other: types" in said[0]
    assert "got a heavy slot" in said[-1]


def test_a_stop_while_waiting_ends_the_wait(tmp_path: Path) -> None:
    with Leases(tmp_path).acquire(HEAVY_LEASE, 1, label="other"):
        slot, _ = _slot(tmp_path)
        stop = threading.Event()
        threading.Timer(0.2, stop.set).start()
        with pytest.raises(StoppedError), slot("types", stop):  # type: ignore[operator]
            pytest.fail("the slot was never free")


def test_a_gate_inside_a_heavy_step_takes_no_second_slot(tmp_path: Path) -> None:
    with Leases(tmp_path).acquire(HEAVY_LEASE, 1, label="other"):
        slot, said = _slot(tmp_path, env={HEAVY_ENV: str(os.getpid())})  # the enclosing heavy step's pid, alive
        with slot("types", threading.Event()) as extra:  # type: ignore[operator]
            assert extra == {}
    assert said == []


def test_zero_slots_means_no_lease(tmp_path: Path) -> None:
    with Leases(tmp_path).acquire(HEAVY_LEASE, 1, label="other"):
        slot, _ = _slot(tmp_path, slots=0)
        with slot("types", threading.Event()) as extra:  # type: ignore[operator]
            assert extra == {}


def test_the_gate_holds_a_slot_only_for_its_heavy_steps(tmp_path: Path) -> None:
    fake = tmp_path / "fake-just"
    fake.write_text(FAKE)
    fake.chmod(0o755)
    (tmp_path / "gate-inputs.toml").write_text('[heavy]\ntypes = "pyrefly"\n')
    leases = tmp_path / "leases"
    env = {**os.environ, "GATE_LEASE_ROOT": str(leases), "GATE_SLOTS": "0", "GATE_HEAVY_SLOTS": "1"}
    cmd = [sys.executable, "-m", "gate_runner", "steps", "--repo", str(tmp_path), "--runner", str(fake)]
    held = Leases(leases).acquire(HEAVY_LEASE, 1, label="gate in /other: types")
    blocked = subprocess.Popen([*cmd, "types"], cwd=tmp_path, env=env, stderr=subprocess.PIPE, text=True)
    free = subprocess.run([*cmd, "lint"], cwd=tmp_path, env=env, capture_output=True, text=True, check=False)
    assert free.returncode == 0  # a light step ran past a held heavy slot
    assert blocked.stderr is not None
    lines: list[str] = []
    while not any("waiting for a heavy slot" in line for line in lines):  # it named the wait: it is queued, not started
        lines.append(blocked.stderr.readline())
    assert blocked.poll() is None  # the heavy one waits
    held.release()
    blocked.communicate(timeout=30)
    assert blocked.returncode == 0


def test_a_repo_still_on_the_old_folder_keeps_its_defaults(tmp_path: Path) -> None:
    (tmp_path / ".blueprint").mkdir()
    (tmp_path / ".blueprint/step-inputs.toml").write_text('lint = ["*.py"]\n')
    assert inputs.declared(tmp_path) == {"lint": ["*.py"]}


def test_the_new_folder_wins_over_the_old_one(tmp_path: Path) -> None:
    (tmp_path / ".blueprint").mkdir()
    (tmp_path / ".blueprint/step-inputs.toml").write_text('lint = ["old"]\n')
    (tmp_path / ".config/blueprint").mkdir(parents=True)
    (tmp_path / ".config/blueprint/step-inputs.toml").write_text('lint = ["new"]\n')
    assert inputs.declared(tmp_path) == {"lint": ["new"]}
