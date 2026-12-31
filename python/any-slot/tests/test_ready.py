from __future__ import annotations

import sys
import time
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest
import stream_proc

from any_slot import (
    BrokenLimitError,
    CommandPreparer,
    Config,
    DiskLowError,
    EnvironmentUnavailableError,
    NeedsPersonError,
    Pool,
    PoolUnstableError,
    RepoNotReadyError,
    Save,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from any_slot.fakes import Script


def _names(pool: Pool, state: str) -> list[str]:
    return [info.name for info in pool.slots() if info.state == state]


def test_prepare_runs_once_per_inputs_digest_and_ready_runs_every_time(
    pool: Pool, script: Script, repo: Path, git: Callable[..., str]
) -> None:
    pool.acquire("run-1", "main").finish()
    pool.acquire("run-2", "main").finish()
    assert (script.prepares, script.readies) == (1, 2)
    (repo / "deps.txt").write_text("v2", encoding="utf-8")
    git(repo, "commit", "-qam", "deps")
    pool.acquire("run-3", "main").finish()
    assert (script.prepares, script.readies) == (2, 3)


def test_a_damaged_slot_is_set_aside_and_a_fresh_one_takes_its_place(pool: Pool) -> None:
    slot = pool.acquire("run-1", "main")
    slot.finish()
    (slot.path / ".venv" / "ok").unlink()
    with pool.acquire("run-2", "main") as again:
        assert again.name == "slot-2"
    assert {info.name: info.state for info in pool.slots()} == {"slot-1": "broken", "slot-2": "ready"}


def test_a_slot_that_fails_ready_twice_while_a_fresh_checkout_passes_is_set_aside(pool: Pool, script: Script) -> None:
    pool.acquire("run-1", "main").finish()
    script.ready_fails.extend(["unknown", "unknown"])
    with pool.acquire("run-2", "main") as slot:
        assert slot.name == "slot-2", "names are never reused"
    states = {info.name: info.state for info in pool.slots()}
    assert states["slot-1"] == "broken"
    assert "ready failed" in next(info.why for info in pool.slots() if info.name == "slot-1")
    assert next(info.path.parent.name for info in pool.slots() if info.name == "slot-1") == ".broken"


def test_when_the_commit_itself_fails_ready_nothing_is_marked_broken(pool: Pool, script: Script) -> None:
    pool.acquire("run-1", "main").finish()
    script.ready_fails.extend(["unknown", "unknown", "unknown"])
    with pytest.raises(RepoNotReadyError) as caught:
        pool.acquire("run-2", "main")
    assert caught.value.step == "ready"
    assert _names(pool, "broken") == []


def test_a_failure_the_preparer_blames_on_the_commit_is_not_retried_elsewhere(pool: Pool, script: Script) -> None:
    script.prepare_fails.append("repo")
    with pytest.raises(RepoNotReadyError):
        pool.acquire("run-1", "main")
    assert _names(pool, "broken") == []


def test_a_failure_in_the_environment_blames_nobody(pool: Pool, script: Script) -> None:
    script.prepare_fails.append("environment")
    with pytest.raises(EnvironmentUnavailableError):
        pool.acquire("run-1", "main")
    assert _names(pool, "broken") == []


def test_a_failure_nobody_can_place_waits_for_a_person_when_probing_is_off(pool: Pool, script: Script) -> None:
    script.probe = False
    script.prepare_fails.append("unknown")
    with pytest.raises(NeedsPersonError) as caught:
        pool.acquire("run-1", "main")
    assert caught.value.name == "slot-1"
    assert _names(pool, "broken") == ["slot-1"]
    assert "prepare failed" in pool.slots()[0].why


def test_a_pinned_pool_never_retires_a_slot_by_itself(make: Callable[[Config | None], Pool], config: Config, script: Script) -> None:
    pool = make(replace(config, pinned=True))
    pool.acquire("run-1", "main").finish()
    script.ready_fails.extend(["unknown", "unknown"])
    with pytest.raises(NeedsPersonError):
        pool.acquire("run-2", "main")
    assert [info.name for info in pool.slots()] == ["slot-1"]


def test_checking_a_slot_with_scrub_prepares_it_again(pool: Pool, script: Script) -> None:
    pool.acquire("run-1", "main").finish()
    info = pool.check("slot-1", scrub=True)
    assert info.state == "ready"
    assert script.prepares == 2


def test_two_retirements_in_the_window_stop_the_replacing(make: Callable[[Config | None], Pool], config: Config, script: Script) -> None:
    pool = make(replace(config, max_slots=3, breaker_limit=2))
    pool.acquire("run-0", "main").finish()
    for number in (1, 2):
        script.ready_fails.extend(["unknown", "unknown"])
        pool.acquire(f"retire-{number}", "main").finish()
    script.ready_fails.extend(["unknown", "unknown"])
    with pytest.raises(PoolUnstableError):
        pool.acquire("run-9", "main")


def test_broken_slots_with_unsaved_work_are_never_deleted(make: Callable[[Config | None], Pool], config: Config) -> None:
    pool = make(replace(config, max_broken=1, max_slots=3, breaker_limit=9))
    held = [pool.acquire(f"run-{number}", "main") for number in (1, 2)]
    for number, slot in enumerate(held, start=1):
        (slot.path / "work.txt").write_text(str(number), encoding="utf-8")
        slot.keep("stopped here")
    pool.retire("slot-1", "damaged")
    with pytest.raises(BrokenLimitError) as caught:
        pool.retire("slot-2", "damaged")
    assert caught.value.kept == ("slot-1",)
    broken = {info.name: info for info in pool.slots()}
    assert broken["slot-1"].files == ("work.txt",)


def test_a_clean_broken_slot_makes_room_for_the_next(make: Callable[[Config | None], Pool], config: Config) -> None:
    pool = make(replace(config, max_broken=1, max_slots=3, breaker_limit=9))
    first = pool.acquire("run-1", "main")
    second = pool.acquire("run-2", "main")
    first.finish()
    second.finish()
    pool.retire("slot-1", "first")
    pool.retire("slot-2", "second")
    assert [info.name for info in pool.slots() if info.state == "broken"] == ["slot-2"]


def test_creation_stops_when_the_disk_is_low(repo: Path, script: Script, env: dict[str, str]) -> None:
    pool = Pool(repo, script, env, Config(min_free_gb=20.0, disk_free=lambda _path: 3.0))
    with pytest.raises(DiskLowError) as caught:
        pool.acquire("run-1", "main")
    assert caught.value.free_gb == pytest.approx(3.0)
    assert pool.slots() == ()


def test_create_prepares_slots_ahead_of_time(pool: Pool) -> None:
    made = pool.create(2)
    assert [info.state for info in made] == ["ready", "ready"]
    assert pool.acquire("run-1", "main").name == "slot-1"


def test_a_probe_is_remembered_for_the_same_commit(pool: Pool, script: Script) -> None:
    first = pool.probe("main")
    second = pool.probe("main")
    assert first.ok
    assert second.ok
    assert script.prepares == 1


def test_a_stopped_pause_still_leaves_the_slot_ready(pool: Pool) -> None:
    slot = pool.acquire("run-1", "main")
    (slot.path / "work.txt").write_text("x", encoding="utf-8")
    slot.finish(Save.PAUSE)
    assert _names(pool, "ready") == ["slot-1"]


def test_the_command_preparer_kills_everything_the_command_started(tmp_path: Path) -> None:
    marker = tmp_path / "child.pid"
    nap = "import time; time.sleep(60)"
    code = f"import subprocess, sys; p = subprocess.Popen([sys.executable, '-c', {nap!r}]); open({str(marker)!r}, 'w').write(str(p.pid))"
    outcome = CommandPreparer(ready_argv=(sys.executable, "-c", code)).ready(tmp_path)
    assert outcome.ok
    pid = int(marker.read_text(encoding="utf-8"))
    deadline = time.monotonic() + 5
    while stream_proc.alive(pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not stream_proc.alive(pid), "the background child outlived its command"


def test_the_command_preparer_times_out_and_reports_the_tail(tmp_path: Path) -> None:
    outcome = CommandPreparer(
        ready_argv=(sys.executable, "-c", "import time; print('started', flush=True); time.sleep(30)"), ready_timeout_s=1.0
    ).ready(tmp_path)
    assert not outcome.ok
    assert "timed out" in outcome.output
    assert "started" in outcome.output


def test_the_command_preparer_reports_failure_and_missing_programs(tmp_path: Path) -> None:
    assert not CommandPreparer(ready_argv=(sys.executable, "-c", "raise SystemExit(3)")).ready(tmp_path).ok
    missing = CommandPreparer(ready_argv=("definitely-not-a-program",)).ready(tmp_path)
    assert not missing.ok
    assert CommandPreparer().ready(tmp_path).ok
