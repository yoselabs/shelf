from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest
from gate_runner import gate_lease, plan
from gate_runner_python.stages import run_tests

if TYPE_CHECKING:
    from collections.abc import Callable

pytestmark = pytest.mark.usefixtures("_test_process", "_private_pool_sizing")


@pytest.fixture
def _test_process(monkeypatch: pytest.MonkeyPatch) -> None:
    def run(cmd: list[str], **kwargs: object) -> SimpleNamespace:
        for arg in cmd:
            if arg.startswith("--gate-runner-lanes="):
                Path(arg.split("=", 1)[1]).write_text(json.dumps({"lanes": []}), encoding="utf-8")
            if arg.startswith("--gate-runner-outcomes="):
                Path(arg.split("=", 1)[1]).write_text(
                    json.dumps({"clean": True, "complete": True, "closed": True, "maxfail": False, "bad": []}), encoding="utf-8"
                )
        return SimpleNamespace(returncode=0, secs=0.0, timed_out=None)

    monkeypatch.setattr("gate_runner_python.stages.run_process", run)


@pytest.fixture
def memory_files(monkeypatch: pytest.MonkeyPatch, _private_pool_sizing: None) -> dict[Path, str]:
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
    monkeypatch.setattr("gate_runner_python.stages.detect", plan.detect)
    return files


@pytest.mark.parametrize("case", [(0.0, 16, 4), (11.0, 16, 2), (0.0, 3, 2)])
def test_a_release_pool_grows_only_when_cpu_and_memory_are_free(
    project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, case: tuple[float, int, int], memory_files: dict[Path, str]
) -> None:
    load, free_gb, size = case
    memory_files[Path("/proc/meminfo")] = f"MemAvailable: {free_gb * 1024**2} kB\n"
    monkeypatch.setattr(os, "getloadavg", lambda: (load, load, load))
    monkeypatch.setattr(os, "sched_getaffinity", Mock(return_value=set(range(14))), raising=False)
    root = project(a="\n".join(f"def test_{i}():\n    pass\n" for i in range(40)))
    said: list[str] = []
    assert run_tests(["."], cwd=root, env=os.environ, workers=2, grow_to=4, on_output=said.append).ok
    assert f"pool: {size} workers" in "".join(said)


@pytest.mark.parametrize(
    "case",
    [(0, None, "other", 4), (33, None, "other", 1), (33, None, "self", 1), (0, 8, "other", 4), (33, 8, "other", 1)],
)
@pytest.mark.usefixtures("memory_files")
def test_a_pool_shares_cpus_with_another_test_run(
    project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, case: tuple[float, int | None, str, int]
) -> None:
    load, grow_to, owner, size = case
    monkeypatch.setattr(os, "getloadavg", lambda: (load, load, load))
    monkeypatch.setattr(os, "sched_getaffinity", Mock(return_value=set(range(8))), raising=False)
    root = project(a="\n".join(f"def test_{i}():\n    pass\n" for i in range(40)))
    env = {**os.environ, "GATE_TEST_SLOTS": "2", "GATE_RUNNER_TEST_PID": str(os.getpid()) if owner == "self" else "999999999"}
    said: list[str] = []
    with gate_lease.Leases(Path(env["GATE_LEASE_ROOT"])).acquire("tests", gate_lease.OwnLimit(2)):
        assert run_tests(["."], cwd=root, workers=8, grow_to=grow_to, env=env, on_output=said.append).ok
    output = "".join(said)
    assert f"pool: {size} workers" in output
    assert ("fair share 4" in output) == (owner == "other" and size == 4)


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
    assert "pool: 1 workers" in output
    assert "lease folder" in output
    assert str(blocked) in output


@pytest.mark.usefixtures("memory_files")
def test_idle_cpus_use_measurement_despite_stale_load_and_record_the_source(
    project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    root = project(a="\n".join(f"def test_{i}():\n    pass\n" for i in range(40)))
    monkeypatch.setattr(os, "getloadavg", lambda: (33.0, 33.0, 33.0))
    monkeypatch.setattr(os, "sched_getaffinity", Mock(return_value=set(range(14))), raising=False)
    monkeypatch.setattr("gate_runner.pool_claims.measure", Mock(return_value=0.0))
    detail = root / "detail"
    detail.mkdir()
    said: list[str] = []
    assert run_tests(
        ["."],
        cwd=root,
        workers=2,
        grow_to=4,
        env={**os.environ, "GATE_DETAIL_DIR": str(detail), "GATE_STEP": "test"},
        on_output=said.append,
    ).ok
    assert "pool: 4 workers" in "".join(said)
    assert "source measured, busy 0.00, claimed 0" in "".join(said)
    decision = json.loads((detail / "test.pools.jsonl").read_text(encoding="utf-8"))
    assert (decision["source"], decision["busy"], decision["claimed"]) == ("measured", 0, 0)
    assert not list((root / "leases" / "pool-claims").glob("*.json"))


@pytest.mark.usefixtures("memory_files")
def test_worker_launch_failure_releases_the_pool_claim(project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch) -> None:
    root = project(a="\n".join(f"def test_{i}():\n    pass\n" for i in range(40)))
    monkeypatch.setattr(os, "getloadavg", lambda: (0.0, 0.0, 0.0))
    monkeypatch.setattr(os, "sched_getaffinity", Mock(return_value=set(range(4))), raising=False)

    def failed(cmd: list[str], **kwargs: object) -> None:
        assert list((root / "leases" / "pool-claims").glob("*.json"))
        message = "could not launch pytest"
        raise OSError(message)

    monkeypatch.setattr("gate_runner_python.stages.run_process", failed)
    with pytest.raises(OSError, match="could not launch"):
        run_tests(["."], cwd=root, workers=2, env=os.environ)
    assert not list((root / "leases" / "pool-claims").glob("*.json"))
