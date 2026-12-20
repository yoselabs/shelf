"""Sessions of more than one worktree, supervisors that die, and records that name processes that are not ours any more."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from typing import TYPE_CHECKING

from process_lock import probe
from stream_proc import alive, proc_start

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from tests.conftest import Dev, Yard  # pyrefly: ignore[missing-import]

_GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def _git(cwd: Path, *args: str) -> None:
    env = {"PATH": os.environ["PATH"], "HOME": str(cwd), **_GIT_ENV}
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, env=env, check=True, capture_output=True, timeout=60
    )


def _port(url: str) -> int:
    return int(url.rsplit(":", 1)[1].rstrip("/"))


def test_two_worktrees_of_one_repo_get_four_urls_and_each_web_its_own_api(dev: Callable[[str], Dev], tmp_path: Path) -> None:
    main = dev("repo")
    _git(main.root, "init", "-q", "-b", "main")
    _git(main.root, "commit", "-q", "--allow-empty", "-m", "one")
    _git(main.root, "worktree", "add", "-q", str(tmp_path / "other"), "-b", "other")
    other = dev("other")
    spec = main.service("api") + main.service("web", options='needs = ["api"]\nprimary = true')
    main.write(spec)
    other.write(spec)
    assert main.cli("up").returncode == 0
    assert other.cli("up").returncode == 0
    first, second = main.urls(), other.urls()
    assert len({*first.values(), *second.values()}) == 4
    for urls in (first, second):
        assert json.loads(main.fetch(urls["web"], "/env"))["DEV_API_URL"] == urls["api"]
    assert main.status().record.repo == other.status().record.repo == "repo"
    assert "repo @ other" in other.cli("status").stdout


def test_services_die_with_a_supervisor_that_is_killed(dev: Callable[[str], Dev]) -> None:
    wt = dev("wt")
    wt.write(
        wt.service("api", "--ignore-term")  # a service that shrugs off SIGTERM is killed all the same
        + wt.service("web", "--ignore-term", listen="port", options='needs = ["api"]')
        + wt.service("worker", options='needs = ["api"]')
    )
    assert wt.cli("up").returncode == 0
    pid, _ = wt.supervisor()
    children = [(row.pid, row.start) for row in wt.status().services]
    assert all(alive(p, s) for p, s in children if p is not None and s is not None)
    os.kill(pid, signal.SIGKILL)
    took = wt.wait_until(lambda: not any(alive(p, s) for p, s in children if p is not None), 5)
    assert took < 2.0
    assert not probe(wt.root / ".cache" / "dev" / "session.lock").held


def test_a_recorded_pid_that_is_another_process_now_is_never_signalled(dev: Callable[[str], Dev], yard: Yard) -> None:
    wt = dev("wt")
    wt.write(wt.service("api"))
    bystander = yard.child(subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"]))
    _plant_record(wt, supervisor_pid=2**22 - 3, services=[{"pid": bystander.pid, "start": "not-the-start-of-this-process"}])
    assert wt.cli("stop").returncode == 0
    assert bystander.poll() is None
    assert wt.cli("up").returncode == 0
    assert bystander.poll() is None


def test_a_service_left_by_a_dead_supervisor_is_reaped_by_pid_and_start(dev: Callable[[str], Dev], yard: Yard) -> None:
    wt = dev("wt")
    wt.write(wt.service("api"))
    orphan = yard.child(subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], start_new_session=True))
    _plant_record(wt, supervisor_pid=2**22 - 3, services=[{"pid": orphan.pid, "start": proc_start(orphan.pid)}])
    assert wt.cli("stop").returncode == 0
    wt.wait_until(lambda: orphan.poll() is not None, 10)


def _plant_record(wt: Dev, *, supervisor_pid: int, services: list[dict[str, object]]) -> None:
    rows = [
        {"name": f"s{i}", "ready": "/", "primary": False, "log": "", "url": None, "state": "up", "reason": None, **service}
        for i, service in enumerate(services)
    ]
    record = {
        "session": "planted",
        "repo": "r",
        "worktree": str(wt.root),
        "supervisor_pid": supervisor_pid,
        "supervisor_start": "gone",
        "started": time.time(),
        "max_idle": 0,
        "state": "up",
        "reason": None,
        "failed": None,
        "services": rows,
    }
    path = wt.root / ".cache" / "dev" / "session.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(record), encoding="utf-8")
