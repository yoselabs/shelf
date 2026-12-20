"""A service with no port (a background worker): started, supervised, listed with no port, restarted, stopped, logged."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from stream_proc import alive, stop_pid

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Callable

    from tests.conftest import Dev  # pyrefly: ignore[missing-import]


def _up(dev: Callable[[str], Dev]) -> Dev:
    wt = dev("wt")
    (wt.root / "jobs").mkdir(parents=True)
    wt.write(wt.service("api") + wt.worker("jobs", options='restart_on = ["jobs/*.txt"]'))
    assert wt.cli("up").returncode == 0
    return wt


def test_a_worker_is_started_with_the_session_and_status_says_no_port(dev: Callable[[str], Dev]) -> None:
    wt = _up(dev)
    row = {r.name: r for r in wt.status().services}["jobs"]
    assert (row.url, row.state, alive(row.pid or 0)) == (None, "up", True)
    shown = wt.cli("status").stdout
    assert any(line.split()[:1] == ["jobs"] and "no port" in line and "ready" in line for line in shown.splitlines()), shown
    assert wt.status().ok
    env = json.loads(wt.fetch(wt.urls()["api"], "/env"))
    assert "DEV_JOBS_URL" not in env


def test_status_all_lists_the_worker_with_no_port(
    anywhere: Callable[..., subprocess.CompletedProcess[str]], dev: Callable[[str], Dev]
) -> None:
    wt = _up(dev)
    table = anywhere("status", "--all", cwd=wt.root).stdout
    assert any(line.split()[1:2] == ["jobs"] and "no port" in line for line in table.splitlines()), table
    rows = {r["service"]: r for r in json.loads(anywhere("status", "--all", "--json", cwd=wt.root).stdout)}
    assert (rows["jobs"]["url"], rows["jobs"]["state"]) == (None, "up")


def test_a_worker_restarts_by_name_and_on_a_saved_file_and_the_others_keep_running(dev: Callable[[str], Dev]) -> None:
    wt = _up(dev)
    first = wt.pids()
    assert wt.cli("restart", "jobs").returncode == 0
    second = wt.pids()
    assert second["jobs"] not in {0, first["jobs"]}
    assert second["api"] == first["api"]
    assert not alive(first["jobs"])
    (wt.root / "jobs" / "queue.txt").write_text("edited", encoding="utf-8")
    wt.wait_until(lambda: wt.pids()["jobs"] not in {0, second["jobs"]} and wt.status().ok, 60)
    assert wt.pids()["api"] == first["api"]


def test_a_killed_worker_is_respawned_by_the_supervisor(dev: Callable[[str], Dev]) -> None:
    wt = _up(dev)
    old = wt.pids()["jobs"]
    row = {r.name: r for r in wt.status().services}["jobs"]
    assert row.start is not None
    stop_pid(old, row.start)
    wt.wait_until(lambda: wt.pids()["jobs"] not in {0, old} and wt.status().ok, 60)


def test_stop_stops_the_worker_and_logs_shows_its_log(
    anywhere: Callable[..., subprocess.CompletedProcess[str]], dev: Callable[[str], Dev]
) -> None:
    wt = _up(dev)
    pid = wt.pids()["jobs"]
    logs = anywhere("logs", "jobs", cwd=wt.root)
    assert "service-banner" in logs.stdout, logs
    assert wt.cli("stop").returncode == 0
    assert not alive(pid)
