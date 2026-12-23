"""One gate at a time: a second gate waits for the slot, says who holds it, never waits forever, and never waits on its own parent."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from typing import TYPE_CHECKING

import pytest
from any_lease import Leases, OwnLimit
from gate_runner.gate_lease import GATE_LEASE, LEASED_ENV, default_gate_slots, default_root, gate_holder, hold

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from any_lease import Lease


def _later(seconds: float, lease: Lease) -> Callable[[], None]:
    """Release `lease` `seconds` after the waiter's first line, never before it waits (a loaded box starts it late)."""
    return lambda: threading.Timer(seconds, lease.release).start()


def _hold(
    root: Path,
    env: dict[str, str] | None = None,
    *,
    slots: int = 1,
    limit: float = 5.0,
    stale: float | None = None,
    holder: str = "",
    once_said: Callable[[], None] | None = None,
) -> tuple[dict[str, str], list[str]]:
    """Run `hold` and collect what it says. `once_said` runs on the first line it says."""
    said: list[str] = []

    def say(line: str) -> None:
        said.append(line)
        if once_said is not None and len(said) == 1:
            once_said()

    with hold(
        root,
        slots=slots,
        wait_limit=limit,
        label="gate in /me",
        env=env or {},
        say=say,
        poll=0.02,
        stale_after=stale,
        holder=holder,
    ) as child:
        return child, said


def test_a_free_box_runs_at_once_and_says_nothing(tmp_path: Path) -> None:
    child, said = _hold(tmp_path)
    assert said == []
    assert child[LEASED_ENV] == str(os.getpid())  # the steps' own gates take no second slot while this gate lives


def test_a_busy_box_is_waited_for_with_one_line_naming_the_holder(tmp_path: Path) -> None:
    first = Leases(tmp_path).acquire(GATE_LEASE, 1, label="gate in /other")
    _, said = _hold(tmp_path, once_said=_later(0.3, first))
    assert len(said) == 2
    assert "waiting for a gate slot, held by gate in /other (pid" in said[0]
    assert "got the gate slot after" in said[1]


def test_a_long_wait_says_nothing_between_the_notices(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = Leases(tmp_path).acquire(GATE_LEASE, 1, label="gate in /other (branch b): blueprint secrets lint-changed")
    _, said = _hold(tmp_path, once_said=_later(0.6, first))
    assert [line.split(",")[0].split(":")[0] for line in said] == ["gate", "gate"]  # the notice, then "got the gate slot"
    assert not any("still waiting" in line for line in said)


def test_a_wait_repeats_its_notice_only_every_repeat_interval(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("gate_runner.gate_lease.REPEAT_WAIT_NOTICE", 0.25)
    first = Leases(tmp_path).acquire(GATE_LEASE, 1, label="gate in /other (branch b)")
    _, said = _hold(tmp_path, once_said=_later(0.8, first))
    notices = [line for line in said if "waiting for a gate slot" in line]
    assert 2 <= len(notices) <= 4
    assert "gate in /other (branch b)" in notices[0]


def test_a_waiting_gate_names_the_holder_by_its_agent_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    who = 'Claude session "Fix - the gate" (7e30e21f)'
    first = Leases(tmp_path).acquire(GATE_LEASE, 1, label="gate in /other (branch b): blueprint", meta={"holder": who})
    _, said = _hold(tmp_path, once_said=_later(0.6, first))
    assert f"held by {who}, gate in /other (branch b)" in said[0]


def test_a_gate_writes_its_holder_where_waiters_read_it(tmp_path: Path) -> None:
    with hold(tmp_path, slots=1, wait_limit=5.0, label="gate in /me", env={}, say=print, holder="manual run (d@m)"):
        (occupant,) = Leases(tmp_path).holders(GATE_LEASE, OwnLimit(1))
        assert occupant.holder is not None
        assert occupant.holder.meta["holder"] == "manual run (d@m)"


@pytest.mark.parametrize(
    ("env", "who"),
    [
        ({"GATE_HOLDER": "release script", "CI": "1"}, "release script"),
        ({"CI": "true"}, "CI run (d@m)"),
        ({}, "manual run (d@m)"),
    ],
)
def test_the_holder_is_gate_holder_else_the_agent_session(tmp_path: Path, env: dict[str, str], who: str) -> None:
    assert gate_holder(env, home=tmp_path, user="d", host="m", cwd=tmp_path) == who


def _scanner_on_path(tmp_path: Path) -> str:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    tool = bin_dir / "mdatp"
    tool.write_text("#!/bin/sh\n", encoding="utf-8")
    tool.chmod(0o755)
    return str(bin_dir)


def test_a_box_with_an_on_access_scanner_runs_two_gates_at_once(tmp_path: Path) -> None:
    assert default_gate_slots({"PATH": _scanner_on_path(tmp_path)}) == 2


def test_a_box_without_a_scanner_runs_five_gates_at_once(tmp_path: Path) -> None:
    assert default_gate_slots({"PATH": str(tmp_path)}) == 5


def test_gate_slots_overrides_the_default(tmp_path: Path) -> None:
    assert default_gate_slots({"PATH": _scanner_on_path(tmp_path), "GATE_SLOTS": "3"}) == 3


def test_a_gate_asking_for_two_runs_beside_an_older_gate_on_one(tmp_path: Path) -> None:
    """Gates on older code declare limit 1 in gate.limit and use unit 0; a newer gate uses unit 1 and leaves the file alone."""
    older = Leases(tmp_path).acquire(GATE_LEASE, 1, label="gate in /old")
    child, said = _hold(tmp_path, slots=2, limit=0.2)
    older.release()
    assert child[LEASED_ENV] == str(os.getpid())
    assert said == []
    assert (tmp_path / f"{GATE_LEASE}.limit").read_text(encoding="utf-8") == "1"


def test_a_gate_writes_no_box_limit(tmp_path: Path) -> None:
    _hold(tmp_path, slots=2)
    assert not (tmp_path / f"{GATE_LEASE}.limit").exists()


def test_a_live_fresh_holder_is_waited_for_past_the_limit(tmp_path: Path) -> None:
    first = Leases(tmp_path).acquire(GATE_LEASE, 1, label="gate in /other")
    _, said = _hold(tmp_path, limit=0.1, once_said=_later(0.5, first))
    assert not any("running anyway" in line for line in said)
    assert any("got the gate slot" in line for line in said)


def test_a_stale_holder_is_overridden_at_the_limit(tmp_path: Path) -> None:
    with Leases(tmp_path).acquire(GATE_LEASE, 1, label="hung"):
        child, said = _hold(tmp_path, limit=0.2, stale=0.0)
    assert any("running anyway" in line and "min old" in line for line in said)
    assert any("stale" in line and f"pid {os.getpid()}" in line for line in said)
    assert child[LEASED_ENV] == str(os.getpid())


def test_a_holder_whose_pid_is_gone_is_overridden(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("gate_runner.gate_lease.alive", lambda _pid: False)
    with Leases(tmp_path).acquire(GATE_LEASE, 1, label="orphan"):
        _, said = _hold(tmp_path, limit=0.1)
    assert any("holder is gone" in line for line in said)


def test_a_waiter_in_the_holders_own_repo_is_told_so_at_once(tmp_path: Path) -> None:
    first = Leases(tmp_path).acquire(GATE_LEASE, 1, label="gate in /me")
    _, said = _hold(tmp_path, once_said=_later(0.2, first))
    assert "a gate already runs in this repo" in said[0]


def test_a_flag_left_by_a_dead_gate_waives_nothing(tmp_path: Path) -> None:
    child, said = _hold(tmp_path, {LEASED_ENV: "1"})  # a bare flag from an older gate
    assert child[LEASED_ENV] == str(os.getpid())
    assert said == []
    with Leases(tmp_path).acquire(GATE_LEASE, 1, label="other"):
        _, said = _hold(tmp_path, {LEASED_ENV: "999999999"}, limit=0.1, stale=0.0)
    assert any("running anyway" in line for line in said)  # it queued: the stale flag did not skip the lease


def test_the_lease_root_does_not_follow_a_rewritten_home(tmp_path: Path) -> None:
    real = default_root({})
    assert default_root({"HOME": str(tmp_path)}) == real
    assert default_root({"XDG_CACHE_HOME": str(tmp_path)}) == tmp_path / "gate-leases"
    assert default_root({"GATE_LEASE_ROOT": str(tmp_path / "x")}) == tmp_path / "x"


def test_an_unusable_lease_folder_warns_and_runs(tmp_path: Path) -> None:
    blocked = tmp_path / "file"
    blocked.write_text("not a folder")
    child, said = _hold(blocked / "leases")
    assert any("unusable" in line for line in said)
    assert LEASED_ENV in child


def test_a_gate_inside_a_gate_takes_no_slot_so_it_cannot_wait_on_its_parent(tmp_path: Path) -> None:
    with Leases(tmp_path).acquire(GATE_LEASE, 1, label="parent"):
        mine = {LEASED_ENV: str(os.getpid())}
    child, said = _hold(tmp_path, mine, limit=0.1)
    assert said == []
    assert child == mine


def test_zero_slots_turns_the_lease_off(tmp_path: Path) -> None:
    with Leases(tmp_path).acquire(GATE_LEASE, 1, label="other"):
        _, said = _hold(tmp_path, slots=0, limit=0.1)
    assert said == []


def test_two_slots_let_two_gates_share_the_box(tmp_path: Path) -> None:
    with Leases(tmp_path).acquire(GATE_LEASE, 2, label="one"):
        _, said = _hold(tmp_path, slots=2, limit=0.1)
    assert said == []


def test_the_steps_verb_queues_behind_a_held_slot_and_still_runs(tmp_path: Path) -> None:
    fake = tmp_path / "fake-just"
    fake.write_text('#!/bin/sh\necho "$1" >> "$RUNS"\n')
    fake.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if k != LEASED_ENV}
    cmd = [
        sys.executable,
        "-m",
        "gate_runner",
        "steps",
        "--runner",
        str(fake),
        "--lease-root",
        str(tmp_path / "l"),
        "--gate-wait",
        "0.3",
        "--gate-slots",
        "1",
        "a",
    ]
    with Leases(tmp_path / "l").acquire(GATE_LEASE, 1, label="holder"):
        wanted = {**env, "RUNS": str(tmp_path / "r"), "GATE_STALE_AFTER": "0"}
        done = subprocess.run(cmd, env=wanted, capture_output=True, text=True, check=False, cwd=tmp_path)
    assert done.returncode == 0
    assert "waiting for a gate slot, held by holder" in done.stderr
    assert "running anyway" in done.stderr
    assert (tmp_path / "r").read_text() == "a\n"
