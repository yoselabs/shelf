"""Real children and real sockets, released at teardown: a test that leaks one leaves a port held for the next."""

from __future__ import annotations

import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from stream_proc import stop_tree

if TYPE_CHECKING:
    import socket
    from collections.abc import Iterator

HERE = Path(__file__).parent
FOREIGN = str(HERE / "_foreign.py")
CHILD_SERVER = str(HERE / "_child_server.py")
WRAPPER = str(HERE / "_wrapper.py")
ASGI_DIR = str(HERE)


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
