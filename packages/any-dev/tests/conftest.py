"""Real children and real sockets, released at teardown: a test that leaks one leaves a port held for the next."""

from __future__ import annotations

import http.client
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from stream_proc import stop_pid, stop_tree

import any_dev

if TYPE_CHECKING:
    import socket
    from collections.abc import Callable, Iterator

HERE = Path(__file__).parent
FOREIGN = str(HERE / "_foreign.py")
CHILD_SERVER = str(HERE / "_child_server.py")
SERVICE = str(HERE / "_service.py")
WRAPPER = str(HERE / "_wrapper.py")
ASGI_DIR = str(HERE)


class Dev:
    """One worktree folder: write its spec, run the verbs, read what they left."""

    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def service(name: str, *extra: str, listen: str = "fd", options: str = "") -> str:
        """A ``[[service]]`` of the test service on a held socket (``fd``) or a number (``port``); ``options`` are more TOML lines."""
        flag = ("--fd", "{fd}") if listen == "fd" else ("--port", "{port}")
        command = json.dumps([sys.executable, SERVICE, *flag, *extra])
        return f'[[service]]\nname = "{name}"\nready = "/healthz"\ncommand = {command}\n{options}\n'

    @staticmethod
    def worker(name: str, *extra: str, options: str = "") -> str:
        """A ``[[service]]`` with no ``{fd}``, no ``{port}`` and no ``ready``: a background worker."""
        command = json.dumps([sys.executable, SERVICE, *extra])
        return f'[[service]]\nname = "{name}"\ncommand = {command}\n{options}\n'

    @staticmethod
    def wait_until(condition: Callable[[], bool], timeout: float) -> float:
        """Seconds until ``condition`` held; fails the test at ``timeout``. Polls: what it waits for happens in other processes."""
        began = time.monotonic()
        while not condition():
            assert time.monotonic() - began < timeout, "the condition did not hold in time"
            time.sleep(0.02)
        return time.monotonic() - began

    @staticmethod
    def fetch(url: str, path: str = "/") -> str:
        host, port = urllib.parse.urlsplit(url).netloc.split(":")
        connection = http.client.HTTPConnection(host, int(port), timeout=30)
        try:
            connection.request("GET", path)
            return connection.getresponse().read().decode()
        finally:
            connection.close()

    def write(self, text: str) -> None:
        spec = self.root / ".config" / "dev.toml"
        spec.parent.mkdir(parents=True, exist_ok=True)
        spec.write_text(text, encoding="utf-8")

    def cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        """Run a verb as a real process; an ``up`` stops itself after 10 minutes, so a test that dies leaves no session for 2 hours."""
        extra = ["--max-idle", "600"] if args[0] == "up" and "--max-idle" not in args else []
        return subprocess.run(
            [sys.executable, "-m", "any_dev", args[0], "--root", str(self.root), *args[1:], *extra],
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )

    def status(self) -> any_dev.Status:
        return any_dev.status(self.root)

    def urls(self) -> dict[str, str]:
        return {row.name: row.url or "" for row in self.status().services}

    def pids(self) -> dict[str, int]:
        return {row.name: row.pid or 0 for row in self.status().services}

    def supervisor(self) -> tuple[int, str]:
        record = self.status().record
        assert record is not None
        return record.supervisor_pid, record.supervisor_start

    def teardown(self) -> None:
        """Stop politely, then by identity whatever the record still names: a leaked supervisor would poison the next run."""
        self.cli("stop")
        record = self.status().record
        if record is not None:
            stop_pid(record.supervisor_pid, record.supervisor_start)
            for row in record.services:
                if row.pid is not None and row.start is not None:
                    stop_pid(row.pid, row.start)


class Yard:
    """What one test started: stopped and closed in reverse at teardown."""

    child_server = CHILD_SERVER
    wrapper = WRAPPER
    asgi_dir = ASGI_DIR

    def __init__(self) -> None:
        self.children: list[subprocess.Popen[bytes]] = []
        self.sockets: list[socket.socket] = []

    def keep(self, sock: socket.socket) -> socket.socket:
        self.sockets.append(sock)
        return sock

    def child(self, child: subprocess.Popen[bytes]) -> subprocess.Popen[bytes]:
        self.children.append(child)
        return child

    @staticmethod
    def get(port: int) -> str:
        """The body of GET http://127.0.0.1:port/, the literal address every dev url must use."""
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=30) as response:
            body: bytes = response.read()
        return body.decode()

    def foreign_bind(self, host: str, port: int, option: str) -> str:
        """What a process that never heard of any_dev gets when it binds ``host:port`` with ``option``."""
        out = subprocess.run(
            [sys.executable, FOREIGN, "bind", host, str(port), option], capture_output=True, text=True, timeout=30, check=True
        )
        return out.stdout.strip()

    def foreign_listener(self, host: str, port: int = 0) -> int:
        """A foreign process listening on ``host:port`` (0 picks one); returns the port once it is ready."""
        proc = subprocess.Popen([sys.executable, FOREIGN, "listen", host, str(port)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.children.append(proc)
        assert proc.stdout is not None
        word, number = proc.stdout.readline().split()
        assert word == b"ready"
        return int(number)


@pytest.fixture(autouse=True)
def _state_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The user's state folder of one test: the index of sessions never touches the real home, and every child inherits this."""
    state = tmp_path / "state-home"
    monkeypatch.setenv("XDG_STATE_HOME", str(state))
    return state


@pytest.fixture
def anywhere() -> Callable[..., subprocess.CompletedProcess[str]]:
    """``anywhere(*args, cwd=, env=)``: run ``python -m any_dev ...`` as the user would from any folder (no ``--root`` is added)."""

    def run(*args: str, cwd: Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "any_dev", *args],
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
            cwd=cwd,
            env={**os.environ, **(env or {})},
        )

    return run


@pytest.fixture
def dev(tmp_path: Path) -> Iterator[Callable[[str], Dev]]:
    """``dev("name")``: a fresh worktree folder; every one is stopped at teardown."""
    made: list[Dev] = []

    def make(name: str) -> Dev:
        made.append(Dev(tmp_path / name))
        return made[-1]

    yield make
    for each in made:
        each.teardown()


@pytest.fixture
def yard() -> Iterator[Yard]:
    held = Yard()
    yield held
    for sock in reversed(held.sockets):
        sock.close()
    for child in reversed(held.children):
        if child.stdin is not None:
            child.stdin.close()
        stop_tree(child)
        for pipe in (child.stdout, child.stderr):
            if pipe is not None:
                pipe.close()
