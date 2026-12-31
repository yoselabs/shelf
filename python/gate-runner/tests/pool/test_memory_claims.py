from __future__ import annotations

import fcntl
import json
from typing import TYPE_CHECKING

import pytest
from gate_runner import Resources, plan, pool_claims

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(("age", "expected"), [(0.0, 2), (9.9, 2), (10.0, 4)])
def test_starting_workers_reserve_memory_before_allocating(tmp_path: Path, age: float, expected: int) -> None:
    now = 100.0
    folder = tmp_path / "pool-claims"
    folder.mkdir()
    with (folder / "peer.json").open("w+", encoding="utf-8") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        json.dump({"workers": 2, "created": now - age}, held)
        held.flush()
        with pool_claims.reserve(
            Resources(32, 2),
            {"GATE_LEASE_ROOT": str(tmp_path)},
            lambda r: plan.workers(5000, r),
            lambda _: None,
            measurements=pool_claims.PoolMeasurements(activity=lambda _: 0.0, clock=lambda: now),
        ) as pool:
            assert pool.workers == expected
            assert plan.pool_decision(5000, pool.resources)["ram_workers"] == expected


def test_reserved_memory_keeps_one_worker_and_never_grows_a_pool() -> None:
    resources = Resources(32, 1, starting=4)
    assert plan.workers(5000, resources) == 1
