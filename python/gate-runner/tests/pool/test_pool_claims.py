from __future__ import annotations

import fcntl
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from gate_runner import Resources, workers
from gate_runner.pool_claims import reserve, reserve_jobs


@pytest.fixture
def sizing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    monkeypatch.setattr("gate_runner.pool_claims.measure", Mock(return_value=0.0))
    monkeypatch.setattr("gate_runner.pool_claims.affinity", lambda: frozenset(range(4)))
    monkeypatch.setattr("gate_runner.pool_claims.cpu_share", Mock(return_value=None))
    monkeypatch.setattr("gate_runner.pool_claims.os.getpid", lambda: 42)
    monkeypatch.setattr("gate_runner.pool_claims.monotonic", lambda: 100.0)
    return {"GATE_LEASE_ROOT": str(tmp_path)}


def test_two_sizers_reserve_the_free_cores_before_workers_start(sizing: dict[str, str]) -> None:
    notices: list[str] = []
    with (
        reserve(Resources(4, 16, load=20), sizing, lambda r: workers(5000, r, cap=2), notices.append) as first,
        reserve(Resources(4, 16, load=20), sizing, lambda r: workers(5000, r), notices.append) as second,
    ):
        assert first.workers == second.workers == 2
        assert second.resources.claimed == 2
        assert first.resources.source == "measured"
    assert not list((Path(sizing["GATE_LEASE_ROOT"]) / "pool-claims").glob("*.json"))
    assert notices == []


def test_dead_claims_are_cleaned_and_failures_release_the_claim(sizing: dict[str, str]) -> None:
    folder = Path(sizing["GATE_LEASE_ROOT"]) / "pool-claims"
    folder.mkdir()
    dead = folder / "dead.json"
    dead.write_text(json.dumps({"pid": 99, "workers": 4}), encoding="utf-8")

    def fail_pool() -> None:
        with reserve(Resources(4, 16), sizing, lambda r: workers(5000, r), lambda line: None) as held:
            assert held.workers == 4
            assert not dead.exists()
            message = "worker launch failed"
            raise RuntimeError(message)

    with pytest.raises(RuntimeError, match="worker launch failed"):
        fail_pool()
    assert not list(folder.glob("*.json"))


def test_nested_pool_reuses_the_parent_claim(sizing: dict[str, str]) -> None:
    with (
        reserve(Resources(4, 16), sizing, lambda r: workers(5000, r, cap=2), lambda line: None) as parent,
        reserve(Resources(4, 16), parent.env, lambda r: workers(5000, r), lambda line: None) as child,
    ):
        assert child.workers == 2
        assert child.env == parent.env
        assert len(list((Path(sizing["GATE_LEASE_ROOT"]) / "pool-claims").glob("*.json"))) == 1


@pytest.mark.parametrize("pid", [1, 42, 999999999])
def test_claim_lifetime_depends_on_the_lock_in_every_pid_namespace(sizing: dict[str, str], pid: int) -> None:
    folder = Path(sizing["GATE_LEASE_ROOT"]) / "pool-claims"
    folder.mkdir()
    claim = folder / "peer.json"
    with claim.open("w+", encoding="utf-8") as owner:
        fcntl.flock(owner, fcntl.LOCK_EX)
        json.dump({"pid": pid, "workers": 2, "created": 100.0}, owner)
        owner.flush()
        with reserve(Resources(4, 16), sizing, lambda r: workers(5000, r), lambda line: None) as pool:
            assert pool.resources.claimed == 2
            assert claim.exists()
    with reserve(Resources(4, 16), sizing, lambda r: workers(5000, r), lambda line: None) as pool:
        assert pool.resources.claimed == 0
        assert pool.workers == 4
        assert not claim.exists()


@pytest.mark.parametrize(("age", "expected"), [(0, 4), (9.9, 4), (10, 8)])
def test_starting_claims_cannot_be_hidden_by_unrelated_busy_cores(
    sizing: dict[str, str], monkeypatch: pytest.MonkeyPatch, age: float, expected: int
) -> None:
    monkeypatch.setattr("gate_runner.pool_claims.measure", Mock(return_value=6.0))
    folder = Path(sizing["GATE_LEASE_ROOT"]) / "pool-claims"
    folder.mkdir()
    with (folder / "peer.json").open("w+", encoding="utf-8") as owner:
        fcntl.flock(owner, fcntl.LOCK_EX)
        json.dump({"pid": 1, "workers": 4, "created": 100.0 - age}, owner)
        owner.flush()
        with reserve(Resources(14, 16), sizing, lambda r: workers(5000, r), lambda line: None) as pool:
            assert pool.workers == expected


def test_startup_reservations_keep_the_minimum_floor(sizing: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("gate_runner.pool_claims.measure", Mock(return_value=4.0))
    with (
        reserve(Resources(4, 16), sizing, lambda r: workers(5000, r), lambda line: None),
        reserve(Resources(4, 16), sizing, lambda r: workers(5000, r), lambda line: None) as pool,
    ):
        assert pool.workers == 1


@pytest.mark.parametrize("failure", ["measurement", "claims"])
def test_sizing_failures_report_once_and_keep_running(sizing: dict[str, str], monkeypatch: pytest.MonkeyPatch, failure: str) -> None:
    def unavailable(*args: object) -> float:
        message = "unavailable"
        raise OSError(message)

    if failure == "measurement":
        monkeypatch.setattr("gate_runner.pool_claims.measure", unavailable)
    else:
        Path(sizing["GATE_LEASE_ROOT"], "pool-claims").write_text("blocked", encoding="utf-8")
    notices: list[str] = []
    with reserve(Resources(4, 16, load=20), sizing, lambda r: workers(5000, r), notices.append) as held:
        assert held.workers == 1
        assert held.resources.source == "load"
    assert len(notices) == 1


@pytest.mark.parametrize("busy", [0.0, 2.0, 4.0])
def test_job_pools_and_test_pools_reserve_the_same_cores(sizing: dict[str, str], monkeypatch: pytest.MonkeyPatch, busy: float) -> None:
    monkeypatch.setattr("gate_runner.pool_claims.detect", lambda: Resources(4, 16, load=20))
    monkeypatch.setattr("gate_runner.pool_claims.measure", Mock(return_value=busy))
    notices: list[str] = []
    with (
        reserve(Resources(4, 16), sizing, lambda r: workers(5000, r, cap=2), notices.append) as tests,
        reserve_jobs(8, sizing, notices.append) as scans,
        reserve_jobs(8, sizing, notices.append) as another,
    ):
        assert tests.workers == max(1, min(2, 4 - int(busy)))
        assert scans.workers == max(1, 4 - int(busy) - tests.workers)
        assert another.workers == 1
        assert another.resources.claimed == tests.workers + scans.workers
    assert not list((Path(sizing["GATE_LEASE_ROOT"]) / "pool-claims").glob("*.json"))
    assert notices == []


def test_job_count_caps_the_claim_and_job_failure_releases_it(sizing: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("gate_runner.pool_claims.detect", lambda: Resources(4, 16))

    def fail_job() -> None:
        with reserve_jobs(1, sizing, lambda line: None) as pool:
            assert pool.workers == 1
            message = "job failed"
            raise RuntimeError(message)

    with pytest.raises(RuntimeError, match="job failed"):
        fail_job()
    with reserve_jobs(8, sizing, lambda line: None) as pool:
        assert pool.workers == 4


def test_a_busy_coordination_lock_does_not_block_sizing(sizing: dict[str, str]) -> None:
    folder = Path(sizing["GATE_LEASE_ROOT"]) / "pool-claims"
    folder.mkdir()
    notices: list[str] = []
    with (folder / "lock").open("a") as owner:
        fcntl.flock(owner, fcntl.LOCK_EX)
        with reserve(Resources(4, 16), sizing, lambda r: workers(5000, r), notices.append) as pool:
            assert pool.workers == 4
            assert pool.resources.source == "load"
    assert len(notices) == 1


def test_a_crashed_process_leaves_a_reclaimable_claim(sizing: dict[str, str]) -> None:
    child = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import os\n"
                "from gate_runner import Resources, workers\n"
                "from gate_runner.pool_claims import reserve\n"
                "with reserve(Resources(4, 16), os.environ, lambda r: workers(5000, r), lambda line: None):\n"
                "    os._exit(17)\n"
            ),
        ],
        env={**os.environ, **sizing},
        check=False,
        timeout=10,
    )
    assert child.returncode == 17
    folder = Path(sizing["GATE_LEASE_ROOT"]) / "pool-claims"
    assert len(list(folder.glob("*.json"))) == 1
    with reserve(Resources(4, 16), sizing, lambda r: workers(5000, r), lambda line: None) as pool:
        assert pool.resources.claimed == 0
        assert pool.workers == 4
    assert not list(folder.glob("*.json"))


def test_a_busy_coordination_lock_does_not_hold_the_claim_open(sizing: dict[str, str]) -> None:
    folder = Path(sizing["GATE_LEASE_ROOT"]) / "pool-claims"
    folder.mkdir()
    notices: list[str] = []
    with (folder / "lock").open("a") as owner, reserve(Resources(4, 16), sizing, lambda r: workers(5000, r), notices.append):
        fcntl.flock(owner, fcntl.LOCK_EX)
    assert len(notices) == 1
    with reserve(Resources(4, 16), sizing, lambda r: workers(5000, r), notices.append) as pool:
        assert pool.resources.claimed == 0
    assert not list(folder.glob("*.json"))
