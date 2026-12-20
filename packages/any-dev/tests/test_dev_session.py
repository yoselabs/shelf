"""A session as an agent drives it: real supervisor, real services, real sockets (scenarios 7, 9, 12, 14 and more)."""

from __future__ import annotations

import json
import os
import pty
import socket
import subprocess
import sys
import threading
import time
from typing import TYPE_CHECKING

import pytest
from process_lock import probe
from stream_proc import alive

if TYPE_CHECKING:
    from collections.abc import Callable

    from tests.conftest import Dev  # pyrefly: ignore[missing-import]

Make = "Callable[[str], Dev]"


def _hammer(port: int, stop: threading.Event, wins: list[int], tries: list[int]) -> None:
    """A process that never heard of any_dev, binding the port in a loop: plain, then SO_REUSEADDR."""
    reuse = False
    while not stop.is_set():
        with socket.socket() as foreign:
            if reuse:
                foreign.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            tries.append(1)
            try:
                foreign.bind(("127.0.0.1", port))
            except OSError:
                pass
            else:
                wins.append(1)
        reuse = not reuse


def test_restart_keeps_the_port_while_a_foreign_process_tries_to_take_it(dev: Callable[[str], Dev]) -> None:
    wt = dev("wt")
    wt.write(wt.service("api"))
    assert wt.cli("up").returncode == 0
    url, pid = wt.urls()["api"], wt.pids()["api"]
    port = int(url.rsplit(":", 1)[1].rstrip("/"))
    stop, wins, tries = threading.Event(), [], []
    thread = threading.Thread(target=_hammer, args=(port, stop, wins, tries))
    thread.start()
    try:
        restarted = wt.cli("restart", "api")
    finally:
        stop.set()
        thread.join()
    assert restarted.returncode == 0, restarted.stderr
    assert (wins, len(tries) > 20) == ([], True)  # the foreign bind never succeeded, and it really tried
    assert wt.urls()["api"] == url
    assert wt.pids()["api"] != pid
    assert wt.fetch(url, "/pid") == str(wt.pids()["api"])


@pytest.mark.serial
def test_up_on_a_live_session_starts_nothing_and_answers_fast(dev: Callable[[str], Dev]) -> None:
    wt = dev("wt")
    wt.write(wt.service("api") + wt.service("web", options='needs = ["api"]\nprimary = true'))
    first = wt.cli("up")
    assert first.returncode == 0, first.stdout + first.stderr
    before = (wt.supervisor(), wt.pids(), wt.urls())
    began = time.perf_counter()
    second = wt.cli("up")
    took = time.perf_counter() - began
    assert second.returncode == 0
    assert took < 1.0
    assert (wt.supervisor(), wt.pids(), wt.urls()) == before
    lines = [line for line in first.stdout.splitlines() if "http://" in line]
    assert [line for line in second.stdout.splitlines() if "http://" in line] == lines
    assert "<- open this" in lines[1]


def test_a_service_that_never_becomes_ready_fails_the_up_and_leaves_nothing_running(dev: Callable[[str], Dev]) -> None:
    wt = dev("wt")
    pidfile = wt.root / "api.pid"
    wt.write(wt.service("api", "--never-ready", "--pidfile", str(pidfile), options="start_timeout = 1"))
    result = wt.cli("up")
    assert result.returncode == 1
    assert "service-banner" in result.stdout  # the last lines of the service's log
    assert "startup timed out" in result.stdout
    pid = int(pidfile.read_text())
    wt.wait_until(lambda: not alive(pid) and not probe(wt.root / ".cache" / "dev" / "session.lock").held, 5)
    assert wt.cli("status").returncode == 1


def test_a_failing_before_command_stops_the_up_before_any_service_starts(dev: Callable[[str], Dev]) -> None:
    wt = dev("wt")
    pidfile = wt.root / "api.pid"
    wt.write(
        wt.service("api", "--pidfile", str(pidfile))
        + '[session]\nbefore = ["python3", "-c", "print(\'seeding broke\'); raise SystemExit(3)"]\n'
    )
    result = wt.cli("up")
    assert result.returncode == 1
    assert "seeding broke" in result.stdout
    assert not pidfile.exists()


def test_before_runs_to_the_end_ahead_of_every_service(dev: Callable[[str], Dev]) -> None:
    wt = dev("wt")
    seed = wt.root / "seed.txt"
    wt.write(
        wt.service("api", "--needs-file", str(seed)) + f'[session]\nbefore = ["python3", "-c", "open({str(seed)!r}, \'w\').close()"]\n'
    )
    assert wt.cli("up").returncode == 0


def test_services_start_after_the_ones_they_need_and_are_told_their_urls(dev: Callable[[str], Dev]) -> None:
    wt = dev("wt")
    wt.write(wt.service("web", options='needs = ["api"]') + wt.service("api"))
    assert wt.cli("up").returncode == 0
    urls = wt.urls()
    env = json.loads(wt.fetch(urls["web"], "/env"))
    assert env["DEV_API_URL"] == urls["api"]
    assert env["PORT"] == urls["web"].rsplit(":", 1)[1].rstrip("/")
    assert env["DEV_SESSION"]
    assert "DEV_API_URL" not in json.loads(wt.fetch(urls["api"], "/env"))


def test_a_port_service_is_started_on_its_number_and_restarts(dev: Callable[[str], Dev]) -> None:
    wt = dev("wt")
    wt.write(wt.service("web", listen="port"))
    assert wt.cli("up").returncode == 0
    url = wt.urls()["web"]
    assert json.loads(wt.fetch(url, "/env"))["PORT"] == url.rsplit(":", 1)[1].rstrip("/")
    assert wt.cli("restart", "web").returncode == 0
    assert wt.fetch(url, "/pid") == str(wt.pids()["web"])


def test_stop_releases_the_ports_and_stops_the_services(dev: Callable[[str], Dev]) -> None:
    wt = dev("wt")
    wt.write(wt.service("api"))
    wt.cli("up")
    url, pid = wt.urls()["api"], wt.pids()["api"]
    stopped = wt.cli("stop")
    assert (stopped.returncode, stopped.stdout.strip()) == (0, "dev: stopped")
    assert not alive(pid)
    with socket.socket() as probe_socket:
        assert probe_socket.connect_ex(("127.0.0.1", int(url.rsplit(":", 1)[1].rstrip("/")))) != 0
    assert wt.cli("stop").stdout.strip() == "dev: not running"
    assert wt.cli("status").returncode == 1


def test_a_session_over_max_rss_mb_is_stopped_and_status_names_the_breach(dev: Callable[[str], Dev]) -> None:
    wt = dev("wt")
    pidfile = wt.root / "api.pid"
    wt.write(wt.service("api", "--eat", "60", "--pidfile", str(pidfile)) + "[session]\nmax_rss_mb = 30\n")
    wt.cli("up")
    lock = wt.root / ".cache" / "dev" / "session.lock"
    wt.wait_until(lambda: not probe(lock).held, 15)
    pid = int(pidfile.read_text())
    assert not alive(pid)
    result = wt.cli("status")
    assert result.returncode == 1
    assert "max_rss_mb" in result.stdout
    assert "api" in result.stdout


def _age_the_session(wt: Dev, seconds: float) -> None:
    """Make the idle clock read ``seconds`` of silence: it is the mtime of ``touched``, which every asking moves to now."""
    old = time.time() - seconds
    os.utime(wt.root / ".cache" / "dev" / "touched", (old, old))


def test_a_session_nobody_asks_about_stops_itself(dev: Callable[[str], Dev]) -> None:
    wt = dev("wt")
    wt.write(wt.service("api"))
    assert wt.cli("up", "--max-idle", "600").returncode == 0
    lock = wt.root / ".cache" / "dev" / "session.lock"
    _age_the_session(wt, 700)
    wt.wait_until(lambda: not probe(lock).held, 15)
    assert "idle" in wt.cli("status").stdout


def test_asking_about_a_session_restarts_its_idle_clock(dev: Callable[[str], Dev]) -> None:
    wt = dev("wt")
    wt.write(wt.service("api"))
    assert wt.cli("up", "--max-idle", "600").returncode == 0
    touched = wt.root / ".cache" / "dev" / "touched"
    for verb in ("status", "up"):
        _age_the_session(wt, 500)
        assert wt.cli(verb).returncode == 0
        assert time.time() - touched.stat().st_mtime < 60
    _age_the_session(wt, 500)
    assert wt.cli("restart", "api").returncode == 0
    assert time.time() - touched.stat().st_mtime < 60
    assert probe(wt.root / ".cache" / "dev" / "session.lock").held


def test_a_session_started_from_a_terminal_never_stops_for_idleness_and_one_without_stops_after_two_hours(
    dev: Callable[[str], Dev],
) -> None:
    person, agent = dev("person"), dev("agent")
    for wt in (person, agent):
        wt.write(wt.service("api"))
    leader, follower = pty.openpty()
    try:
        subprocess.run(
            [sys.executable, "-m", "any_dev", "up", "--root", str(person.root)],
            stdin=follower,
            capture_output=True,
            timeout=120,
            check=True,
        )
        subprocess.run(
            [sys.executable, "-m", "any_dev", "up", "--root", str(agent.root)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=120,
            check=True,
        )
    finally:
        os.close(leader)
        os.close(follower)
    assert person.status().record.max_idle == 0
    assert agent.status().record.max_idle == 7200
