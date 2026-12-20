"""``spawn_leader``: a session leader that inherits exactly the descriptors it is given and that ``stop_tree`` stops whole."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest
from stream_proc import alive, proc_start, spawn_leader, stop_tree

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

_REPORT = "import os,sys; print(os.getsid(0), os.getpid(), sorted(n for n in range(3, 64) if os.path.exists(f'/dev/fd/{n}')), flush=True)"


@pytest.fixture
def listener() -> Iterator[socket.socket]:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        yield sock


def test_the_child_leads_its_own_session_and_inherits_only_the_descriptor_it_was_given(listener: socket.socket) -> None:
    child = spawn_leader([sys.executable, "-c", _REPORT], pass_fds=(listener.fileno(),), stdout=subprocess.PIPE)
    out, _ = child.communicate(timeout=60)
    session, pid, inherited = out.decode().split(maxsplit=2)
    assert int(session) == int(pid) == child.pid
    assert inherited.strip() == f"[{listener.fileno()}]"
    assert not listener.get_inheritable()


def test_stop_tree_stops_the_child_and_a_grandchild_in_its_session() -> None:
    code = (
        "import subprocess, sys, time\n"
        "g = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        "print(g.pid, flush=True)\n"
        "time.sleep(60)\n"
    )
    child = spawn_leader([sys.executable, "-c", code], stdout=subprocess.PIPE)
    assert child.stdout is not None
    grandchild = int(child.stdout.readline())
    start = proc_start(grandchild)
    assert start is not None
    assert stop_tree(child) == ()
    child.stdout.close()
    assert not alive(grandchild, start)


def test_env_and_cwd_are_the_childs(tmp_path: Path) -> None:
    child = spawn_leader(
        [sys.executable, "-c", "import os; print(os.getcwd(), os.environ['LEADER_PROBE'], flush=True)"],
        cwd=tmp_path,
        env={**os.environ, "LEADER_PROBE": "yes"},
        stdout=subprocess.PIPE,
    )
    out, _ = child.communicate(timeout=60)
    assert out.decode().split() == [str(tmp_path.resolve()), "yes"]


def test_a_program_that_does_not_exist_raises_natively() -> None:
    with pytest.raises(FileNotFoundError):
        spawn_leader(["no-such-program-leader"])
