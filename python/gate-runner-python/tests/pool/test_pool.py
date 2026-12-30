from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest
from gate_runner import gate_lease
from gate_runner_python.stages import run_tests

if TYPE_CHECKING:
    from collections.abc import Callable


@pytest.fixture
def memory_files(monkeypatch: pytest.MonkeyPatch) -> dict[Path, str]:
    original = Path.read_text
    files = {
        Path("/proc/meminfo"): f"MemAvailable: {16 * 1024**2} kB\n",
        Path("/proc/self/cgroup"): "",
        Path("/proc/self/mountinfo"): "",
    }

    def memory_text(path: Path, encoding: str | None = None, errors: str | None = None) -> str:
        if path in files:
            return files[path]
        return original(path, encoding=encoding, errors=errors)

    monkeypatch.setattr(Path, "read_text", memory_text)
    monkeypatch.setattr(os, "sysconf_names", {"SC_AVPHYS_PAGES": 1})
    monkeypatch.setattr(os, "sysconf", {"SC_PAGE_SIZE": 4096, "SC_AVPHYS_PAGES": 4194304}.__getitem__)
    return files


@pytest.mark.parametrize("case", [(0.0, 16, 8), (8.0, 16, 4), (0.0, 7, 4)])
@pytest.mark.slow(budget=60, reason="runs real pytest to observe the release pool's size")
def test_a_release_pool_grows_only_when_cpu_and_memory_are_free(
    project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, case: tuple[float, int, int], memory_files: dict[Path, str]
) -> None:
    load, free_gb, size = case
    memory_files[Path("/proc/meminfo")] = f"MemAvailable: {free_gb * 1024**2} kB\n"
    monkeypatch.setattr(os, "getloadavg", lambda: (load, load, load))
    monkeypatch.setattr(os, "sched_getaffinity", Mock(return_value=set(range(14))), raising=False)
    root = project(a="\n".join(f"def test_{i}():\n    pass\n" for i in range(40)))
    said: list[str] = []
    assert run_tests(["."], cwd=root, env=os.environ, workers=4, grow_to=8, on_output=said.append).ok
    assert f"pool: {size} workers" in "".join(said)


@pytest.mark.parametrize(
    "case",
    [(0, None, "other", 7), (33, None, "other", 7), (33, None, "self", 3), (0, 8, "other", 7), (33, 8, "other", 3)],
)
@pytest.mark.slow(budget=60, reason="runs real pytest to observe pool sizing beside a held test lease")
@pytest.mark.usefixtures("memory_files")
def test_a_pool_shares_cpus_with_another_test_run(
    project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, case: tuple[float, int | None, str, int]
) -> None:
    load, grow_to, owner, size = case
    monkeypatch.setattr(os, "getloadavg", lambda: (load, load, load))
    monkeypatch.setattr(os, "sched_getaffinity", Mock(return_value=set(range(14))), raising=False)
    root = project(a="\n".join(f"def test_{i}():\n    pass\n" for i in range(40)))
    env = {**os.environ, "GATE_TEST_SLOTS": "2", "GATE_RUNNER_TEST_PID": str(os.getpid()) if owner == "self" else "999999999"}
    said: list[str] = []
    with gate_lease.Leases(Path(env["GATE_LEASE_ROOT"])).acquire("tests", gate_lease.OwnLimit(2)):
        assert run_tests(["."], cwd=root, workers=8, grow_to=grow_to, env=env, on_output=said.append).ok
    output = "".join(said)
    assert f"pool: {size} workers" in output
    assert ("fair share 7" in output) == (owner == "other")


@pytest.mark.slow(budget=60, reason="runs real pytest with an unusable lease root to observe the fallback warning")
@pytest.mark.usefixtures("memory_files")
def test_an_unreadable_pool_lease_folder_warns_and_keeps_load_sizing(project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(os, "getloadavg", lambda: (33.0, 33.0, 33.0))
    monkeypatch.setattr(os, "sched_getaffinity", Mock(return_value=set(range(14))), raising=False)
    root = project(a="\n".join(f"def test_{i}():\n    pass\n" for i in range(40)))
    blocked = root / "blocked"
    blocked.write_text("not a directory", encoding="utf-8")
    said: list[str] = []
    assert run_tests(["."], cwd=root, workers=8, env={**os.environ, "GATE_LEASE_ROOT": str(blocked)}, on_output=said.append).ok
    output = "".join(said)
    assert "pool: 3 workers" in output
    assert "lease folder" in output
    assert str(blocked) in output
