"""The tasks board picks its own port: a stable preferred one per worktree, the next free one when taken, and says which."""

from __future__ import annotations

import contextlib
import os
import socket
import subprocess
import sys
import urllib.request
from contextlib import closing, contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.tasks_board import listen
from hypothesis import given
from hypothesis import strategies as st

if TYPE_CHECKING:
    from collections.abc import Generator

_LOOPBACK = "127.0.0.1"
_TASK_LOOP_DASH = 3100


def _hold(port: int) -> socket.socket:
    sock = socket.socket()
    try:
        sock.bind((_LOOPBACK, port))
    except OSError:
        sock.close()
        pytest.skip(f"port {port} is held by something else here")
    sock.listen()
    return sock


@pytest.fixture
def fake_bd(tmp_path: Path) -> dict[str, str]:
    """A `bd` that lists no beads, so the board answers 200."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "bd"
    script.write_text("#!/bin/sh\necho '[]'\n", encoding="utf-8")
    script.chmod(0o755)
    return {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "HOME": str(tmp_path)}


@contextmanager
def _board(root: Path, env: dict[str, str], *flags: str) -> Generator[str]:
    root.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(
        [sys.executable, "-I", "-m", "blueprint.tasks_board", *flags], cwd=root, env=env, stdout=subprocess.PIPE, text=True
    )
    try:
        # The board prints its url once it is bound and the url file is written; EOF without it means it died.
        assert proc.stdout is not None
        line = proc.stdout.readline()
        assert line.startswith("tasks board: "), "the board never printed its url"
        url = line.removeprefix("tasks board: ").strip()
        assert (root / ".cache" / "tasks-board.url").read_text(encoding="utf-8") == url
        yield url
    finally:
        proc.terminate()
        proc.wait(timeout=30)
        if proc.stdout is not None:
            proc.stdout.close()


def _port(url: str) -> int:
    return int(url.rsplit(":", 1)[1])


def _answers(url: str) -> bool:
    with urllib.request.urlopen(url, timeout=30) as reply:  # noqa: S310 - the loopback url the board printed
        return bool(reply.status == 200)


def test_the_preferred_port_is_stable_per_worktree_inside_the_range_and_never_the_dashboard_port() -> None:
    a, b = Path("/work/a"), Path("/work/b")
    assert listen.preferred_port(a) == listen.preferred_port(a)
    assert listen.preferred_port(a) != listen.preferred_port(b)
    for root in (a, b, Path("/work/c"), Path("/")):
        assert listen.FLOOR <= listen.preferred_port(root) < listen.FLOOR + listen.SPAN
        assert listen.preferred_port(root) != _TASK_LOOP_DASH


@given(st.text())
def test_any_worktree_path_prefers_a_port_inside_the_range(path: str) -> None:
    assert listen.FLOOR <= listen.preferred_port(Path(path)) < listen.FLOOR + listen.SPAN


def test_a_taken_port_walks_on_to_the_next_free_one_and_wraps_at_the_end_of_the_range() -> None:
    taken = {listen.FLOOR + listen.SPAN - 1, listen.FLOOR}

    def make(port: int) -> int:
        if port in taken:
            raise OSError(48, "Address already in use")
        return port

    assert listen.bind_walking(make, listen.FLOOR + listen.SPAN - 1) == listen.FLOOR + 1


def test_any_other_bind_error_is_not_walked_past() -> None:
    def make(port: int) -> int:
        raise PermissionError(13, "denied")

    with pytest.raises(PermissionError):
        listen.bind_walking(make, listen.FLOOR)


def test_when_the_dashboard_port_and_the_preferred_port_are_held_the_board_binds_another_and_the_url_answers(
    tmp_path: Path, fake_bd: dict[str, str]
) -> None:
    root = tmp_path / "wt"
    root.mkdir()
    preferred = listen.preferred_port(root.resolve())
    held = [_hold(preferred)]
    with contextlib.suppress(pytest.skip.Exception):  # the dashboard itself may be up here: 3100 is held all the same
        held.append(_hold(_TASK_LOOP_DASH))
    with closing(held[0]), _board(root, fake_bd) as url:
        assert _port(url) not in {preferred, _TASK_LOOP_DASH}
        assert _answers(url)
    for sock in held[1:]:
        sock.close()


def test_two_boards_started_with_the_same_preference_get_different_urls_and_both_answer(tmp_path: Path, fake_bd: dict[str, str]) -> None:
    with _board(tmp_path / "one", fake_bd, "--prefer", "21500") as first, _board(tmp_path / "two", fake_bd, "--prefer", "21500") as second:
        assert first != second
        assert _answers(first)
        assert _answers(second)


def test_the_url_file_goes_when_the_board_stops(tmp_path: Path, fake_bd: dict[str, str]) -> None:
    root = tmp_path / "wt"
    with _board(root, fake_bd):
        pass
    assert not (root / ".cache" / "tasks-board.url").exists()
