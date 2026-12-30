from __future__ import annotations

import os

import pytest
from gate_runner import Resources, detect, plan, too_wide, workers
from stream_proc.capture import Captured


@pytest.mark.parametrize(
    ("tests", "cpus", "ram_gb", "expected"),
    [
        (0, 8, 16, 1),
        (1, 8, 16, 1),
        (150, 8, 16, 1),
        (151, 8, 16, 2),
        (400, 8, 16, 3),
        (5000, 14, 64, 8),
        (5000, 8, 16, 8),
        (5000, 2, 16, 2),
        (5000, 8, 1.5, 3),
        (5000, 8, 0.4, 1),
    ],
)
def test_a_run_uses_the_fewest_workers_its_work_the_cores_and_the_memory_allow(tests: int, cpus: int, ram_gb: float, expected: int) -> None:
    assert workers(tests, Resources(cpus=cpus, ram_gb=ram_gb)) == expected


def test_the_cap_and_the_size_of_a_worker_are_the_callers_to_change() -> None:
    assert workers(5000, Resources(cpus=14, ram_gb=64), cap=12) == 12
    assert workers(5000, Resources(cpus=14, ram_gb=64), cap=4) == 4
    assert workers(5000, Resources(cpus=14, ram_gb=64), cap=14, per_worker_tests=1000) == 5


@pytest.mark.parametrize(
    ("tests", "ram", "cap", "load", "expected"),
    [(5000, 64, 8, 0, 7), (5000, 64, 8, 33, 7), (200, 64, 8, 33, 2), (5000, 1.5, 8, 33, 3), (5000, 64, 4, 33, 4)],
)
def test_a_shared_pool_uses_its_cpu_share_instead_of_load(tests: int, ram: float, cap: int, load: float, expected: int) -> None:
    resources = Resources(cpus=14, ram_gb=ram, load=load, fair_share=7)
    assert workers(tests, resources, cap=cap) == expected
    assert "fair share 7" in plan.limiter(tests, resources, cap=cap)


@pytest.mark.parametrize(("load", "expected"), [(0.0, 8), (4.74, 8), (7.08, 6), (12.2, 3), (14.0, 3), (33.0, 3)])
def test_auto_workers_fit_the_cores_left_by_other_work(load: float, expected: int, monkeypatch: pytest.MonkeyPatch) -> None:
    def affinity(pid: int) -> set[int]:
        return set(range(14))

    def sysconf(name: str) -> int:
        return {"SC_PAGE_SIZE": 4096, "SC_AVPHYS_PAGES": 27 * 1024**3 // 4096}[name]

    monkeypatch.setattr(os, "sched_getaffinity", affinity, raising=False)
    monkeypatch.setattr(os, "getloadavg", lambda: (load, 0.0, 0.0))
    monkeypatch.setattr(os, "sysconf_names", {"SC_AVPHYS_PAGES": 1})
    monkeypatch.setattr(os, "sysconf", sysconf)
    resources = detect()
    assert workers(5000, resources) == expected
    assert f"load {load:.2f}" in plan.limiter(5000, resources)


@pytest.mark.parametrize(
    ("selected", "total", "wide"),
    [
        (0, 0, False),
        (50, 100, False),
        (51, 100, True),
    ],
)
def test_a_selection_over_half_of_everything_is_too_wide(selected: int, total: int, wide: bool) -> None:
    assert too_wide(selected, total) is wide


def test_a_box_without_available_pages_reports_the_memory_vm_stat_calls_free(monkeypatch: pytest.MonkeyPatch) -> None:
    vm_stat = "Pages free: 100.\nPages inactive: 50.\nPages speculative: 10.\nPages active: 999999.\n"
    monkeypatch.setattr(os, "sysconf_names", {"SC_PAGE_SIZE": 0})
    monkeypatch.setattr(os, "sysconf", lambda name: 16384)
    monkeypatch.setattr(plan, "capture", lambda *a, **k: Captured(0, vm_stat.encode(), b"", 0.0, False))
    assert detect().ram_gb == pytest.approx(160 * 16384 / 1024**3)


@pytest.mark.parametrize(
    ("tests", "cpus", "ram", "size", "held"),
    [
        (5000, 14, 64, 8, "cap"),
        (5000, 14, 1.5, 3, "ram"),
        (5000, 4, 64, 4, "cpus"),
        (200, 14, 64, 2, "tests"),
    ],
)
def test_a_run_records_the_term_that_sized_its_pool(tests: int, cpus: int, ram: float, size: int, held: str) -> None:
    line = plan.limiter(tests, Resources(cpus=cpus, ram_gb=ram))
    assert line.startswith(f"pool: {size} workers for {tests} tests")
    assert line.endswith(f"limited by {held})")
