from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING

import pytest
from any_lease import Leases, OwnLimit
from gate_runner.gate_lease import (
    GATE_LEASE,
    LEASED_ENV,
    LeaseBusyError,
    cpu_share,
    default_gate_slots,
    default_root,
    gate_holder,
    hold,
    queue_order,
    suite_slot,
)
from gate_runner.slot_queue import order
from process_lock import ProcessLock, probe


def test_pool_sizing_excludes_its_own_slot_and_ignores_released_slots(tmp_path: Path) -> None:
    env = {"GATE_LEASE_ROOT": str(tmp_path), "GATE_TEST_SLOTS": "2"}
    assert cpu_share(14, env) is None
    with Leases(tmp_path).acquire("tests", OwnLimit(2)):
        assert cpu_share(14, env) is None
        assert cpu_share(14, {**env, "GATE_RUNNER_TEST_PID": "999999999"}) == 7
    assert cpu_share(14, env) is None


def test_pool_sizing_reports_an_unreadable_lease_folder(tmp_path: Path) -> None:
    root = tmp_path / "blocked"
    root.write_text("not a directory")
    with pytest.raises(NotADirectoryError):
        cpu_share(14, {"GATE_LEASE_ROOT": str(root), "GATE_TEST_SLOTS": "2"})


@pytest.mark.parametrize(
    ("age", "background", "expected"),
    [(0, False, ["short", "long"]), (301, False, ["long", "short"]), (0, True, ["short", "long"]), (301, True, ["long", "short"])],
)
def test_test_queue_prefers_short_interactive_runs_until_an_older_run_ages(
    tmp_path: Path, age: int, expected: list[str], *, background: bool
) -> None:
    for name, created, seconds, low in (("long", 1000 - age, 600, background), ("short", 1000, 2, False)):
        (tmp_path / f"{name}.json").write_text(json.dumps({"pid": os.getpid(), "created": created, "seconds": seconds, "background": low}))
    (tmp_path / "dead.json").write_text(json.dumps({"pid": 999999999, "created": 0, "seconds": 1, "background": False}))
    (tmp_path / "broken.json").write_text("{")
    assert [p.stem for p in queue_order(tmp_path, now=1000)] == expected


def test_background_test_runs_leave_one_slot_for_interactive_work(tmp_path: Path) -> None:
    with suite_slot(tmp_path, slots=2, env={"GATE_BACKGROUND": "1"}, label="trial", say=lambda _: None):
        held = Leases(tmp_path).holders("tests", OwnLimit(2))
        assert [one.slot for one in held] == [0]
        with suite_slot(tmp_path, slots=2, env={}, label="interactive", say=lambda _: None):
            assert len(Leases(tmp_path).holders("tests", OwnLimit(2))) == 2


def test_an_unusable_queue_falls_back_to_the_test_lease(tmp_path: Path) -> None:
    (tmp_path / "test-queue").write_text("blocked")
    said: list[str] = []
    with suite_slot(tmp_path, slots=2, env={}, label="interactive", say=said.append):
        assert len(Leases(tmp_path).holders("tests", OwnLimit(2))) == 1
    assert any("queue unavailable" in line for line in said)


@pytest.mark.parametrize("slots", [0, -1])
def test_invalid_test_slot_counts_are_refused_before_joining_the_queue(tmp_path: Path, slots: int) -> None:
    with pytest.raises(ValueError, match="at least 1"), suite_slot(tmp_path, slots=slots, env={}, label="invalid", say=lambda _: None):
        pytest.fail("invalid capacity was accepted")


@pytest.mark.parametrize("priority", [False, True])
def test_waiters_take_the_next_slot_by_priority_then_duration(tmp_path: Path, *, priority: bool) -> None:
    queued = {name: threading.Event() for name in ("long", "short")}
    ran: list[str] = []

    def run(name: str, seconds: int) -> None:
        env = {"GATE_TEST_ESTIMATE": str(seconds), "GATE_TEST_PRIORITY": "1" if priority and name == "long" else "0"}
        with suite_slot(tmp_path, slots=1, env=env, label=name, say=lambda _: queued[name].set()):
            ran.append(name)

    with ThreadPoolExecutor(max_workers=2) as pool:
        with Leases(tmp_path).acquire("tests", 1, label="older version"):
            long = pool.submit(run, "long", 600)
            assert queued["long"].wait(5)
            short = pool.submit(run, "short", 1)
            assert queued["short"].wait(5)
            assert not ran
        short.result(timeout=5)
        long.result(timeout=5)
    assert ran == (["long", "short"] if priority else ["short", "long"])


@pytest.mark.parametrize("dead", [False, True])
def test_release_priority_precedes_aged_checks_and_ignores_dead_waiters(tmp_path: Path, *, dead: bool) -> None:
    pid = 999999999 if dead else os.getpid()
    for name, owner, created, priority in (("check", os.getpid(), 0, False), ("trial", pid, 1000, True)):
        (tmp_path / f"{name}.json").write_text(
            json.dumps({"pid": owner, "created": created, "seconds": 600, "background": False, "priority": priority})
        )
    assert [path.stem for path in queue_order(tmp_path, now=1000)] == (["check"] if dead else ["trial", "check"])


@pytest.mark.parametrize("resource", ["tests", "gate"])
def test_release_priority_can_take_the_reserved_background_slot(tmp_path: Path, resource: str) -> None:
    env = {"GATE_BACKGROUND": "1", "GATE_TEST_PRIORITY": "1"}
    slot = (
        hold(tmp_path, slots=2, wait_limit=5, env=env, label="release", say=lambda _: None)
        if resource == "gate"
        else suite_slot(tmp_path, slots=2, env=env, label="release", say=lambda _: None)
    )
    with (
        Leases(tmp_path).acquire(resource, OwnLimit(2)),
        slot,
    ):
        assert len(Leases(tmp_path).holders(resource, OwnLimit(2))) == 2


@pytest.mark.parametrize("killed", [False, True])
@pytest.mark.parametrize("resource", ["tests", "gate"])
def test_release_waiters_coordinate_across_repos_and_processes(tmp_path: Path, resource: str, *, killed: bool) -> None:
    script = """
import os
import sys
from pathlib import Path
from gate_runner.gate_lease import hold, suite_slot
kwargs = dict(slots=1, env=os.environ, label=sys.argv[2], say=lambda _: print('queued', flush=True))
slot = hold(Path(sys.argv[1]), wait_limit=5, poll=0.02, **kwargs) if sys.argv[4] == 'gate' else suite_slot(Path(sys.argv[1]), **kwargs)
with slot:
    with Path(sys.argv[3]).open('a') as log:
        log.write(sys.argv[2] + '\\n')
"""
    children: list[subprocess.Popen[str]] = []
    log = tmp_path / "admissions"
    try:
        with Leases(tmp_path).acquire(resource, OwnLimit(1), label="running check"):
            for name in ("check", "trial"):
                repo = tmp_path / name
                repo.mkdir()
                child = subprocess.Popen(
                    [sys.executable, "-c", script, str(tmp_path), name, str(log), resource],
                    cwd=repo,
                    env={**os.environ, "GATE_TEST_PRIORITY": "1" if name == "trial" else "0"},
                    stdout=subprocess.PIPE,
                    text=True,
                )
                children.append(child)
                assert child.stdout is not None
                assert child.stdout.readline() == "queued\n"
            assert not log.exists()
            if killed:
                children[1].kill()
                children[1].wait(timeout=5)
        for child in children:
            child.wait(timeout=10)
        assert log.read_text().splitlines() == (["check"] if killed else ["trial", "check"])
        assert children[0].returncode == 0
        if not killed:
            assert children[1].returncode == 0
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=5)
            if child.stdout is not None:
                child.stdout.close()


def test_a_short_background_run_queues_behind_a_long_interactive_run(tmp_path: Path) -> None:
    now = 1000
    for name, seconds, background in (("trial", 1, True), ("interactive", 600, False)):
        (tmp_path / f"{name}.json").write_text(
            json.dumps({"pid": os.getpid(), "created": now, "seconds": seconds, "background": background})
        )
    assert [path.stem for path in queue_order(tmp_path, now=now)] == ["interactive", "trial"]


def test_a_second_background_run_waits_while_interactive_work_uses_the_reserved_slot(tmp_path: Path) -> None:
    waiting = threading.Event()

    def trial() -> None:
        with suite_slot(tmp_path, slots=2, env={"GATE_BACKGROUND": "1"}, label="second trial", say=lambda _: waiting.set()):
            assert len(Leases(tmp_path).holders("tests", OwnLimit(2))) == 1

    with ThreadPoolExecutor(max_workers=1) as pool:
        with suite_slot(tmp_path, slots=2, env={"GATE_BACKGROUND": "1"}, label="first trial", say=lambda _: None):
            second = pool.submit(trial)
            assert waiting.wait(5)
            with suite_slot(tmp_path, slots=2, env={}, label="interactive", say=lambda _: None):
                assert len(Leases(tmp_path).holders("tests", OwnLimit(2))) == 2
        second.result(timeout=5)


def test_background_gates_leave_an_outer_gate_slot_for_interactive_work(tmp_path: Path) -> None:
    waiting = threading.Event()
    background = {"GATE_BACKGROUND": "1"}
    with ThreadPoolExecutor(max_workers=1) as pool:
        with hold(tmp_path, slots=2, wait_limit=5, label="trial", env=background, say=lambda _: None):
            second = pool.submit(_hold, tmp_path, background, slots=2, once_said=waiting.set)
            assert waiting.wait(5)
            _, said = _hold(tmp_path, slots=2)
            assert not said
        second.result(timeout=5)


if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from any_lease import Held


def _later(seconds: float, lease: Held) -> Callable[[], None]:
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
    assert child[LEASED_ENV] == str(os.getpid())


def test_an_everyday_gate_yields_a_free_slot_to_a_priority_waiter(tmp_path: Path) -> None:
    queue = tmp_path / "gate-queue"
    queue.mkdir()
    (queue / "trial.json").write_text(json.dumps({"pid": os.getpid(), "created": 0, "seconds": 0, "background": False, "priority": True}))
    with pytest.raises(LeaseBusyError), hold(tmp_path, slots=1, wait_limit=1, wait_total=0, label="check", env={}, say=lambda _: None):
        pytest.fail("an everyday gate overtook a waiting trial")


def test_a_busy_box_is_waited_for_with_one_line_naming_the_holder(tmp_path: Path) -> None:
    first = Leases(tmp_path).acquire(GATE_LEASE, 1, label="gate in /other")
    _, said = _hold(tmp_path, once_said=_later(0.3, first))
    assert len(said) == 2
    assert "waiting for a gate slot, held by gate in /other (pid" in said[0]
    assert "got the gate slot after" in said[1]


def test_a_long_wait_says_nothing_between_the_notices(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = Leases(tmp_path).acquire(GATE_LEASE, 1, label="gate in /other (branch b): blueprint secrets lint-changed")
    _, said = _hold(tmp_path, once_said=_later(0.6, first))
    assert [line.split(",")[0].split(":")[0] for line in said] == ["gate", "gate"]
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
    monkeypatch.setattr("process_lock.alive", lambda _pid, _start=None: False)
    with Leases(tmp_path).acquire(GATE_LEASE, 1, label="orphan"):
        _, said = _hold(tmp_path, limit=0.1)
    assert any("holder is gone" in line for line in said)


def test_a_waiter_in_the_holders_own_repo_is_told_so_at_once(tmp_path: Path) -> None:
    first = Leases(tmp_path).acquire(GATE_LEASE, 1, label="gate in /me")
    _, said = _hold(tmp_path, once_said=_later(0.2, first))
    assert "a gate already runs in this repo" in said[0]


def test_a_flag_left_by_a_dead_gate_waives_nothing(tmp_path: Path) -> None:
    child, said = _hold(tmp_path, {LEASED_ENV: "1"})
    assert child[LEASED_ENV] == str(os.getpid())
    assert said == []
    with Leases(tmp_path).acquire(GATE_LEASE, 1, label="other"):
        _, said = _hold(tmp_path, {LEASED_ENV: "999999999"}, limit=0.1, stale=0.0)
    assert any("running anyway" in line for line in said)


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


@pytest.mark.parametrize(("namespace", "kept"), [("pid:[4026539999]", True), (None, False)])
def test_a_waiter_from_another_pid_namespace_keeps_its_queue_place(tmp_path: Path, namespace: str | None, *, kept: bool) -> None:
    row = {"pid": 999999999, "created": 1000, "seconds": 60, "background": False, "priority": False}
    (tmp_path / "boxed.json").write_text(json.dumps({**row, "ns": namespace} if namespace else row))
    assert [path.stem for path in queue_order(tmp_path, now=1000)] == (["boxed"] if kept else [])


@pytest.mark.parametrize("locked", [False, True])
@pytest.mark.parametrize("pid", [1, 999999999])
def test_lock_backed_waiters_prove_liveness_across_namespaces(tmp_path: Path, pid: int, *, locked: bool) -> None:
    ticket = tmp_path / "boxed.json"
    sidecar = ticket.with_suffix(".lock")
    owner = ProcessLock.acquire_exclusive(sidecar)
    ticket.write_text(json.dumps({"pid": pid, "ns": "other", "created": 0, "seconds": 600, "background": False, "lock": True}))
    (tmp_path / "short.json").write_text(json.dumps({"pid": os.getpid(), "created": 1000, "seconds": 1, "background": False}))
    if not locked:
        owner.release()
    try:
        for _ in range(2):
            ranked = order(tmp_path, now=1000, alive=lambda pid: pid == os.getpid(), namespace="local")
            assert [path.stem for path in ranked] == (["boxed", "short"] if locked else ["short"])
            assert ticket.exists() is locked
            assert sidecar.exists() is locked
    finally:
        owner.release()


@pytest.mark.parametrize(("namespace", "expected"), [("other", ["boxed"]), ("local", []), (None, [])])
def test_legacy_waiters_keep_namespace_and_pid_liveness(tmp_path: Path, namespace: str | None, expected: list[str]) -> None:
    ticket = tmp_path / "boxed.json"
    ticket.write_text(json.dumps({"pid": 999999999, "ns": namespace, "created": 0, "seconds": 60, "background": False}))
    assert [path.stem for path in order(tmp_path, now=1000, alive=lambda _: False, namespace="local")] == expected
    assert ticket.exists()


@pytest.mark.parametrize("resource", ["tests", "gate"])
def test_dead_namespace_tickets_do_not_block_free_slots(tmp_path: Path, resource: str) -> None:
    queue = tmp_path / ("test-queue" if resource == "tests" else "gate-queue")
    queue.mkdir()
    ticket = queue / "boxed.json"
    sidecar = ticket.with_suffix(".lock")
    with ProcessLock.acquire_exclusive(sidecar):
        ticket.write_text(
            json.dumps({"pid": 999999999, "ns": "other", "created": 0, "seconds": 600, "background": False, "priority": True, "lock": True})
        )
    slot = (
        suite_slot(tmp_path, slots=2, env={}, label="interactive", say=lambda _: None)
        if resource == "tests"
        else hold(tmp_path, slots=2, wait_limit=0, wait_total=0, env={}, label="interactive", say=lambda _: None)
    )
    with slot:
        assert len(Leases(tmp_path).holders(resource, OwnLimit(2))) == 1
        assert not ticket.exists()
        assert not sidecar.exists()


def test_an_unprobeable_ticket_lock_preserves_the_waiter(tmp_path: Path) -> None:
    ticket = tmp_path / "boxed.json"
    sidecar = ticket.with_suffix(".lock")
    sidecar.symlink_to(sidecar.name)
    ticket.write_text(json.dumps({"pid": 999999999, "ns": "other", "created": 0, "seconds": 600, "background": False, "lock": True}))
    assert order(tmp_path, now=1000, alive=lambda _: False, namespace="local") == [ticket]
    assert ticket.exists()
    assert sidecar.is_symlink()


def test_concurrent_scanners_remove_an_abandoned_ticket(tmp_path: Path) -> None:
    ticket = tmp_path / "boxed.json"
    sidecar = ticket.with_suffix(".lock")
    with ProcessLock.acquire_exclusive(sidecar):
        ticket.write_text(json.dumps({"pid": 999999999, "ns": "other", "created": 0, "seconds": 600, "background": False, "lock": True}))
    ready = threading.Barrier(2)

    def scan() -> list[Path]:
        ready.wait(timeout=5)
        return order(tmp_path, now=1000, alive=lambda _: False, namespace="local")

    with ThreadPoolExecutor(max_workers=2) as pool:
        scans = [pool.submit(scan) for _ in range(2)]
        assert [one.result(timeout=5) for one in scans] == [[], []]
    assert not ticket.exists()
    assert not sidecar.exists()


@pytest.mark.parametrize("resource", ["tests", "gate"])
def test_waiting_ticket_owners_hold_locks_until_cleanup(tmp_path: Path, resource: str) -> None:
    queue = tmp_path / ("test-queue" if resource == "tests" else "gate-queue")
    seen: list[Path] = []

    def waiting(_: str) -> None:
        tickets = list(queue.glob("*.json"))
        assert len(tickets) == 1
        ticket = tickets[0]
        assert json.loads(ticket.read_text())["lock"] is True
        assert probe(ticket.with_suffix(".lock")).held
        seen.append(ticket)
        message = "stop waiting"
        raise RuntimeError(message)

    slot = (
        suite_slot(tmp_path, slots=1, env={}, label="waiting", say=waiting)
        if resource == "tests"
        else hold(tmp_path, slots=1, wait_limit=0, env={"GATE_TEST_PRIORITY": "1"}, label="waiting", say=waiting)
    )
    with Leases(tmp_path).acquire(resource, OwnLimit(1)), pytest.raises(RuntimeError, match="stop waiting"), slot:
        pytest.fail("a waiting owner took an occupied slot")
    assert len(seen) == 1
    assert not seen[0].exists()
    assert not seen[0].with_suffix(".lock").exists()
