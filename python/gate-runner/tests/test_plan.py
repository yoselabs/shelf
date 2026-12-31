from __future__ import annotations

import os
from pathlib import Path

import pytest
from gate_runner import Resources, detect, plan, too_wide, workers
from stream_proc.capture import Captured


@pytest.fixture
def memory_files(monkeypatch: pytest.MonkeyPatch) -> dict[str, str | OSError]:
    files: dict[str, str | OSError] = {}
    original = Path.read_text

    def read(path: Path, *args: object, **kwargs: object) -> str:
        if not str(path).startswith(("/proc/", "/sys/fs/cgroup/")):
            return original(path)
        value = files.get(str(path), FileNotFoundError(str(path)))
        if isinstance(value, OSError):
            raise value
        return value

    def affinity(pid: int) -> set[int]:
        return set(range(8))

    def sysconf(name: str) -> int:
        return {"SC_PAGE_SIZE": 4096, "SC_AVPHYS_PAGES": 2 * 1024**3 // 4096}[name]

    monkeypatch.setattr(Path, "read_text", read)
    monkeypatch.setattr(os, "sched_getaffinity", affinity, raising=False)
    monkeypatch.setattr(os, "getloadavg", lambda: (0.0, 0.0, 0.0))
    monkeypatch.setattr(os, "sysconf_names", {"SC_AVPHYS_PAGES": 1})
    monkeypatch.setattr(os, "sysconf", sysconf)
    return files


@pytest.mark.parametrize(
    ("leaf", "parent", "available"),
    [
        (("max", 7, 0), ("max", 20, 0), 28),
        ((4, 3, 0), ("max", 20, 0), 1),
        ((4, 4, 3), ("max", 20, 0), 3),
        (("max", 1, 0), (8, 7, 1), 2),
        ((4, 1, 0), (8, 8, 1), 1),
        ((64, 1, 0), ("max", 20, 0), 28),
        ((4, 5, 0), ("max", 20, 0), 0),
    ],
)
def test_linux_pool_uses_available_memory_within_every_cgroup_limit(
    leaf: tuple[str | int, int, int],
    parent: tuple[str | int, int, int],
    available: int,
    memory_files: dict[str, str | OSError],
) -> None:
    memory_files["/proc/meminfo"] = f"MemFree: 1782579 kB\nMemAvailable: {28 * 1024**2} kB\n"
    memory_files["/proc/self/cgroup"] = "0::/tenant/run\n"
    memory_files["/proc/self/mountinfo"] = "29 23 0:26 / /sys/fs/cgroup rw - cgroup2 cgroup rw\n"
    for path, (limit, current, cache) in (("/tenant/run", leaf), ("/tenant", parent)):
        directory = f"/sys/fs/cgroup{path}"
        memory_files[f"{directory}/memory.max"] = str(limit if limit == "max" else int(limit) * 1024**3)
        memory_files[f"{directory}/memory.current"] = str(current * 1024**3)
        memory_files[f"{directory}/memory.stat"] = f"file {current * 1024**3}\ninactive_file {cache * 1024**3}\n"
    resources = detect(memory_limit=lambda: None)
    assert resources.ram_gb == available
    assert workers(5000, resources) == max(1, min(8, available * 2))
    assert workers(5000, Resources(8, resources.ram_gb, fair_share=4)) == max(1, min(4, available * 2))


@pytest.mark.parametrize("value", [FileNotFoundError(), PermissionError(), "MemFree: 1024 kB\n", "MemAvailable: broken kB\n"])
def test_linux_without_readable_available_memory_uses_sysconf(value: str | OSError, memory_files: dict[str, str | OSError]) -> None:
    memory_files["/proc/meminfo"] = value
    assert detect(memory_limit=lambda: None).ram_gb == 2


@pytest.mark.parametrize(
    ("membership", "mount_root", "mount_path", "group_path"),
    [
        ("/tenant/run", "/tenant", "/sys/fs/cgroup", "/sys/fs/cgroup/run"),
        ("/", "/", "/sys/fs/cgroup", "/sys/fs/cgroup"),
        ("/run", "/", r"/sys/fs/cgroup/with\040space", "/sys/fs/cgroup/with space/run"),
    ],
)
def test_linux_resolves_the_process_cgroup_under_its_visible_mount(
    membership: str, mount_root: str, mount_path: str, group_path: str, memory_files: dict[str, str | OSError]
) -> None:
    memory_files["/proc/meminfo"] = f"MemAvailable: {28 * 1024**2} kB\n"
    memory_files["/proc/self/cgroup"] = f"1:name=systemd:/other\n0::{membership}\n"
    memory_files["/proc/self/mountinfo"] = f"29 23 0:26 {mount_root} {mount_path} rw - cgroup2 cgroup rw\n"
    memory_files[f"{group_path}/memory.max"] = str(4 * 1024**3)
    memory_files[f"{group_path}/memory.current"] = str(3 * 1024**3)
    assert detect(memory_limit=lambda: None).ram_gb == 1


@pytest.mark.parametrize(
    ("path", "value", "expected"),
    [
        ("/proc/self/cgroup", FileNotFoundError(), 28),
        ("/proc/self/cgroup", "0::/../escape\n", 28),
        ("/proc/self/mountinfo", PermissionError(), 28),
        ("/proc/self/mountinfo", "malformed\n", 28),
        ("/proc/meminfo", PermissionError(), 2),
        ("/sys/fs/cgroup/run/memory.max", "max", 28),
        ("/sys/fs/cgroup/run/memory.max", "broken", 28),
        ("/sys/fs/cgroup/run/memory.max", "-1", 28),
        ("/sys/fs/cgroup/run/memory.current", PermissionError(), 28),
        ("/sys/fs/cgroup/run/memory.current", "broken", 28),
        ("/sys/fs/cgroup/run/memory.stat", PermissionError(), 1),
        ("/sys/fs/cgroup/run/memory.stat", "inactive_file broken\n", 1),
    ],
)
def test_linux_uses_the_memory_information_it_can_read(
    path: str, value: str | OSError, expected: int, memory_files: dict[str, str | OSError]
) -> None:
    memory_files.update(
        {
            "/proc/meminfo": f"MemAvailable: {28 * 1024**2} kB\n",
            "/proc/self/cgroup": "0::/run\n",
            "/proc/self/mountinfo": "29 23 0:26 / /sys/fs/cgroup rw - cgroup2 cgroup rw\n",
            "/sys/fs/cgroup/run/memory.max": str(4 * 1024**3),
            "/sys/fs/cgroup/run/memory.current": str(3 * 1024**3),
            "/sys/fs/cgroup/run/memory.stat": f"inactive_file {2 * 1024**3}\n",
        }
    )
    memory_files[path] = value
    assert detect(memory_limit=lambda: None).ram_gb == expected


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


@pytest.mark.parametrize(("limit", "expected"), [(None, 2), (1024**3, 1), (8 * 1024**3, 2)])
def test_detect_caps_available_ram_only_when_the_run_limit_is_enforceable(
    memory_files: dict[str, str | OSError], limit: int | None, expected: int
) -> None:
    assert detect(memory_limit=lambda: limit).ram_gb == expected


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


@pytest.mark.parametrize(
    ("busy", "claimed", "share", "expected"),
    [
        (0, 0, None, 8),
        (6.2, 4, None, 7),
        (4, 7, None, 7),
        (10, 0, 7, 4),
        (0, 0, 7, 7),
        (33, 0, None, 3),
        (33, 4, 7, 3),
        (33, 12, None, 2),
        (33, 14, 7, 1),
    ],
)
def test_cpu_activity_and_claims_share_one_budget_with_a_floor_inside_the_unclaimed_cores(
    busy: float, claimed: int, share: int | None, expected: int
) -> None:
    resources = Resources(14, 64, load=33, busy=busy, claimed=claimed, fair_share=share, source="measured")
    assert workers(5000, resources) == expected


@pytest.mark.parametrize(("load", "expected"), [(0.0, 8), (4.74, 8), (7.08, 6), (12.2, 3), (14.0, 3), (33.0, 3)])
@pytest.mark.usefixtures("memory_files")
def test_auto_workers_fit_the_cores_left_by_other_work(load: float, expected: int, monkeypatch: pytest.MonkeyPatch) -> None:
    def affinity(pid: int) -> set[int]:
        return set(range(14))

    def sysconf(name: str) -> int:
        return {"SC_PAGE_SIZE": 4096, "SC_AVPHYS_PAGES": 27 * 1024**3 // 4096}[name]

    monkeypatch.setattr(os, "sched_getaffinity", affinity, raising=False)
    monkeypatch.setattr(os, "getloadavg", lambda: (load, 0.0, 0.0))
    monkeypatch.setattr(os, "sysconf_names", {"SC_AVPHYS_PAGES": 1})
    monkeypatch.setattr(os, "sysconf", sysconf)
    resources = detect(memory_limit=lambda: None)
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


@pytest.mark.usefixtures("memory_files")
def test_a_box_without_available_pages_reports_the_memory_vm_stat_calls_free(monkeypatch: pytest.MonkeyPatch) -> None:
    vm_stat = "Pages free: 100.\nPages inactive: 50.\nPages speculative: 10.\nPages active: 999999.\n"
    monkeypatch.setattr(os, "sysconf_names", {"SC_PAGE_SIZE": 0})
    monkeypatch.setattr(os, "sysconf", lambda name: 16384)
    monkeypatch.setattr(plan, "capture", lambda *a, **k: Captured(0, vm_stat.encode(), b"", 0.0, False))
    assert detect(memory_limit=lambda: None).ram_gb == pytest.approx(160 * 16384 / 1024**3)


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
    resources = Resources(cpus=cpus, ram_gb=ram)
    decision = plan.pool_decision(tests, resources)
    assert decision["workers"] == size
    assert decision["tests"] == tests
    assert decision["cores"] == cpus
    assert decision["load"] == pytest.approx(0.0)
    assert decision["fair_share"] is None
    assert decision["limited_by"] == held
    line = plan.limiter(tests, resources)
    assert line.startswith(f"pool: {size} workers for {tests} tests")
    assert f"available RAM {ram:.1f} GB" in line
    assert line.endswith(f"limited by {held})")
