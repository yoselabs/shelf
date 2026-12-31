from __future__ import annotations

import fcntl
import json
import os
import subprocess
import sys
from pathlib import Path
from time import monotonic
from unittest.mock import Mock

import pytest
from gate_runner import Resources, workers
from gate_runner.pool_claims import PoolMeasurements, reserve, reserve_jobs


@pytest.fixture
def sizing(tmp_path: Path) -> dict[str, str]:
    return {"GATE_LEASE_ROOT": str(tmp_path)}


def _roomy() -> Resources:
    return Resources(4, 16)


def test_two_sizers_reserve_the_free_cores_before_workers_start(sizing: dict[str, str]) -> None:
    notices: list[str] = []
    with (
        reserve(
            Resources(4, 16, load=20),
            sizing,
            lambda r: workers(5000, r, cap=2),
            notices.append,
            measurements=PoolMeasurements(Mock(return_value=0.0)),
        ) as first,
        reserve(
            Resources(4, 16, load=20),
            sizing,
            lambda r: workers(5000, r),
            notices.append,
            measurements=PoolMeasurements(Mock(return_value=0.0)),
        ) as second,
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
        with reserve(
            Resources(4, 16), sizing, lambda r: workers(5000, r), lambda line: None, measurements=PoolMeasurements(Mock(return_value=0.0))
        ) as held:
            assert held.workers == 4
            assert not dead.exists()
            message = "worker launch failed"
            raise RuntimeError(message)

    with pytest.raises(RuntimeError, match="worker launch failed"):
        fail_pool()
    assert not list(folder.glob("*.json"))


def test_nested_pool_reuses_the_parent_claim(sizing: dict[str, str]) -> None:
    with (
        reserve(
            Resources(4, 16),
            sizing,
            lambda r: workers(5000, r, cap=2),
            lambda line: None,
            measurements=PoolMeasurements(Mock(return_value=0.0)),
        ) as parent,
        reserve(
            Resources(4, 16),
            parent.env,
            lambda r: workers(5000, r),
            lambda line: None,
            measurements=PoolMeasurements(Mock(return_value=0.0)),
        ) as child,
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
        json.dump({"pid": pid, "workers": 2, "created": monotonic()}, owner)
        owner.flush()
        with reserve(
            Resources(4, 16), sizing, lambda r: workers(5000, r), lambda line: None, measurements=PoolMeasurements(Mock(return_value=0.0))
        ) as pool:
            assert pool.resources.claimed == 2
            assert claim.exists()
    with reserve(
        Resources(4, 16), sizing, lambda r: workers(5000, r), lambda line: None, measurements=PoolMeasurements(Mock(return_value=0.0))
    ) as pool:
        assert pool.resources.claimed == 0
        assert pool.workers == 4
        assert not claim.exists()


@pytest.mark.parametrize("inherited", [False, True])
@pytest.mark.parametrize(("age", "expected"), [(0, 4), (9.9, 4), (10, 8)])
def test_starting_claims_cannot_be_hidden_by_unrelated_busy_cores(
    sizing: dict[str, str], monkeypatch: pytest.MonkeyPatch, age: float, expected: int, *, inherited: bool
) -> None:
    if inherited:
        sizing["GATE_RUNNER_BUSY"] = "6.0"
    folder = Path(sizing["GATE_LEASE_ROOT"]) / "pool-claims"
    folder.mkdir()
    with (folder / "peer.json").open("w+", encoding="utf-8") as owner:
        fcntl.flock(owner, fcntl.LOCK_EX)
        json.dump({"pid": 1, "workers": 4, "created": monotonic() - age}, owner)
        owner.flush()
        with reserve(
            Resources(14, 16),
            sizing,
            lambda r: workers(5000, r),
            lambda line: None,
            measurements=PoolMeasurements(Mock(return_value=13.0 if inherited else 6.0)),
        ) as pool:
            assert pool.workers == expected


def test_startup_reservations_keep_the_minimum_floor(sizing: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    with (
        reserve(
            Resources(4, 16), sizing, lambda r: workers(5000, r), lambda line: None, measurements=PoolMeasurements(Mock(return_value=4.0))
        ),
        reserve(
            Resources(4, 16), sizing, lambda r: workers(5000, r), lambda line: None, measurements=PoolMeasurements(Mock(return_value=4.0))
        ) as pool,
    ):
        assert pool.workers == 1


@pytest.mark.parametrize("failure", ["measurement", "claims"])
def test_sizing_failures_report_once_and_keep_running(sizing: dict[str, str], monkeypatch: pytest.MonkeyPatch, failure: str) -> None:
    def unavailable(*args: object) -> float:
        message = "unavailable"
        raise OSError(message)

    activity = Mock(return_value=0.0)
    if failure == "measurement":
        activity = unavailable
    else:
        Path(sizing["GATE_LEASE_ROOT"], "pool-claims").write_text("blocked", encoding="utf-8")
    notices: list[str] = []
    with reserve(
        Resources(4, 16, load=20), sizing, lambda r: workers(5000, r), notices.append, measurements=PoolMeasurements(activity)
    ) as held:
        assert held.workers == 1
        assert held.resources.source == "load"
    assert len(notices) == 1


@pytest.mark.parametrize("busy", [0.0, 2.0, 4.0])
def test_job_pools_and_test_pools_reserve_the_same_cores(sizing: dict[str, str], busy: float) -> None:
    notices: list[str] = []
    with (
        reserve(
            Resources(4, 16),
            sizing,
            lambda r: workers(5000, r, cap=2),
            notices.append,
            measurements=PoolMeasurements(Mock(return_value=busy)),
        ) as tests,
        reserve_jobs(8, sizing, notices.append, activity=Mock(return_value=busy), machine=_roomy) as scans,
        reserve_jobs(8, sizing, notices.append, activity=Mock(return_value=busy), machine=_roomy) as another,
    ):
        assert tests.workers == max(1, min(2, 4 - int(busy)))
        assert scans.workers == max(1, 4 - int(busy) - tests.workers)
        assert another.workers == 1
        assert another.resources.claimed == tests.workers + scans.workers
    assert not list((Path(sizing["GATE_LEASE_ROOT"]) / "pool-claims").glob("*.json"))
    assert notices == []


def test_job_count_caps_the_claim_and_job_failure_releases_it(sizing: dict[str, str]) -> None:

    def fail_job() -> None:
        with reserve_jobs(1, sizing, lambda line: None, activity=Mock(return_value=0.0), machine=_roomy) as pool:
            assert pool.workers == 1
            message = "job failed"
            raise RuntimeError(message)

    with pytest.raises(RuntimeError, match="job failed"):
        fail_job()
    with reserve_jobs(8, sizing, lambda line: None, activity=Mock(return_value=0.0), machine=_roomy) as pool:
        assert pool.workers == 4


def test_a_busy_coordination_lock_does_not_block_sizing(sizing: dict[str, str]) -> None:
    folder = Path(sizing["GATE_LEASE_ROOT"]) / "pool-claims"
    folder.mkdir()
    notices: list[str] = []
    with (folder / "lock").open("a") as owner:
        fcntl.flock(owner, fcntl.LOCK_EX)
        with reserve(
            Resources(4, 16), sizing, lambda r: workers(5000, r), notices.append, measurements=PoolMeasurements(Mock(return_value=0.0))
        ) as pool:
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
    with reserve(
        Resources(4, 16), sizing, lambda r: workers(5000, r), lambda line: None, measurements=PoolMeasurements(Mock(return_value=0.0))
    ) as pool:
        assert pool.resources.claimed == 0
        assert pool.workers == 4
    assert not list(folder.glob("*.json"))


@pytest.mark.parametrize("busy", ["0", "2.5", "4"])
def test_gate_activity_replaces_live_sampling(sizing: dict[str, str], busy: str) -> None:
    sizing["GATE_RUNNER_BUSY"] = busy
    activity = Mock(side_effect=AssertionError("live sampling must not run"))
    with reserve(Resources(4, 16), sizing, lambda r: workers(5000, r), lambda line: None, measurements=PoolMeasurements(activity)) as pool:
        assert pool.resources.busy == pytest.approx(float(busy))
        assert pool.workers == {"0": 4, "2.5": 1, "4": 1}[busy]
    activity.assert_not_called()


def test_direct_pool_sizing_still_measures_live_activity(sizing: dict[str, str]) -> None:
    activity = Mock(return_value=2.0)
    with reserve(Resources(4, 16), sizing, lambda r: workers(5000, r), lambda line: None, measurements=PoolMeasurements(activity)) as pool:
        assert pool.resources.busy == pytest.approx(2.0)
        assert pool.workers == 2
    activity.assert_called_once_with(Path(sizing["GATE_LEASE_ROOT"]) / "pool-claims" / "activity")


@pytest.mark.parametrize("busy", ["", "broken", "nan", "inf", "-1", "4.1"])
def test_invalid_gate_activity_warns_and_uses_the_existing_load_fallback(sizing: dict[str, str], busy: str) -> None:
    sizing["GATE_RUNNER_BUSY"] = busy
    said: list[str] = []
    activity = Mock(side_effect=AssertionError("invalid inherited activity must not be ignored"))
    with reserve(
        Resources(4, 16, load=3), sizing, lambda r: workers(5000, r), said.append, measurements=PoolMeasurements(activity)
    ) as pool:
        assert pool.resources.source == "load"
        assert pool.workers == 1
    assert len(said) == 1
    assert "using load-based sizing" in said[0]
    activity.assert_not_called()


def test_a_busy_coordination_lock_does_not_hold_the_claim_open(sizing: dict[str, str]) -> None:
    folder = Path(sizing["GATE_LEASE_ROOT"]) / "pool-claims"
    folder.mkdir()
    notices: list[str] = []
    with (
        (folder / "lock").open("a") as owner,
        reserve(
            Resources(4, 16), sizing, lambda r: workers(5000, r), notices.append, measurements=PoolMeasurements(Mock(return_value=0.0))
        ),
    ):
        fcntl.flock(owner, fcntl.LOCK_EX)
    assert len(notices) == 1
    with reserve(
        Resources(4, 16), sizing, lambda r: workers(5000, r), notices.append, measurements=PoolMeasurements(Mock(return_value=0.0))
    ) as pool:
        assert pool.resources.claimed == 0
    assert not list(folder.glob("*.json"))
