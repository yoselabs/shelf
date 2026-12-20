"""spawn_with_socket: a child answers on the held descriptor through every wrapper the design names, or the result says which drops it."""

from __future__ import annotations

import shutil
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest

from any_dev import FD, hold, preferred_port, spawn_with_socket

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import Yard  # pyrefly: ignore[missing-import]


def _held(yard: Yard, name: str) -> tuple[int, int]:
    """A held socket for this test, as (its descriptor number, its port)."""
    sock = yard.keep(hold(preferred_port("any-dev-tests", name, "handoff")))
    return sock.fileno(), sock.getsockname()[1]


def test_a_child_inherits_only_the_held_socket(yard: Yard) -> None:
    sock = yard.keep(hold(preferred_port("any-dev-tests", "only-fd", "handoff")))
    child = spawn_with_socket([sys.executable, yard.child_server, "fds", FD], sock, stdout=subprocess.PIPE)
    yard.child(child)
    out, _ = child.communicate(timeout=60)
    assert out.decode().strip() == f"[{sock.fileno()}]"
    assert not sock.get_inheritable()


def test_an_argv_without_the_descriptor_placeholder_is_refused(yard: Yard) -> None:
    sock = yard.keep(hold(preferred_port("any-dev-tests", "no-fd", "handoff")))
    with pytest.raises(ValueError, match="names no"):
        spawn_with_socket([sys.executable, "-c", "pass"], sock)


def test_a_stdlib_server_answers_on_the_handed_socket(yard: Yard) -> None:
    sock = yard.keep(hold(preferred_port("any-dev-tests", "stdlib", "handoff")))
    yard.child(spawn_with_socket([sys.executable, yard.child_server, "serve", FD], sock))
    assert yard.get(sock.getsockname()[1]) == "holder-ok"


def test_uvicorn_fd_answers_on_a_tcp_socket_despite_its_unix_socket_label(yard: Yard) -> None:
    """Scenario 5: uvicorn config.py wraps `--fd` as AF_UNIX; a TCP listener handed to it still serves (uvicorn 0.51.0)."""
    sock = yard.keep(hold(preferred_port("any-dev-tests", "uvicorn", "handoff")))
    argv = [sys.executable, "-m", "uvicorn", "--app-dir", yard.asgi_dir, "_asgi_app:app", "--fd", FD, "--log-level", "warning"]
    yard.child(spawn_with_socket(argv, sock, cwd=yard.asgi_dir))
    assert yard.get(sock.getsockname()[1]) == "uvicorn-ok"


def test_a_python_wrapper_that_passes_the_descriptor_on_keeps_the_port_answering(yard: Yard) -> None:
    sock = yard.keep(hold(preferred_port("any-dev-tests", "wrapper", "handoff")))
    yard.child(spawn_with_socket([sys.executable, yard.wrapper, FD], sock))
    assert yard.get(sock.getsockname()[1]) == "holder-ok"


def test_uv_run_keeps_the_descriptor(yard: Yard) -> None:
    uv = shutil.which("uv")
    assert uv, "uv is the repo's toolchain; a test run without it is not a run"
    sock = yard.keep(hold(preferred_port("any-dev-tests", "uv-run", "handoff")))
    argv = [uv, "run", "--no-project", "--offline", "--python", sys.executable, "python", yard.child_server, "serve", FD]
    yard.child(spawn_with_socket(argv, sock))
    assert yard.get(sock.getsockname()[1]) == "holder-ok"


def _runnable(command: list[str], cwd: Path) -> bool:
    """True when the tool starts here (a version shim with no version selected for this folder does not)."""
    return subprocess.run(command, cwd=cwd, capture_output=True, timeout=60, check=False).returncode == 0


def test_pnpm_exec_drops_the_descriptor_so_a_service_behind_it_gets_a_port_not_a_socket(yard: Yard, tmp_path: Path) -> None:
    """Scenario 6, RED for pnpm: `pnpm exec` starts its command with only descriptors 0-2, so EBADF reaches a server given `--fd`.

    Measured with pnpm 10.32.1 on node 24.14.0. This pins the fact so the design cannot lean on it; when a pnpm release
    keeps the descriptor this test fails, and the design may use `{fd}` behind pnpm.
    """
    pnpm = shutil.which("pnpm")
    if pnpm is None:
        pytest.skip("pnpm is not on PATH")
    (tmp_path / "package.json").write_text('{"name": "any-dev-probe", "version": "1.0.0"}\n', encoding="utf-8")
    if not _runnable([pnpm, "--version"], tmp_path):
        pytest.skip("pnpm does not start in a plain folder here")
    sock = yard.keep(hold(preferred_port("any-dev-tests", "pnpm", "handoff")))
    child = spawn_with_socket([pnpm, "exec", sys.executable, yard.child_server, "fds", FD], sock, cwd=tmp_path, stdout=subprocess.PIPE)
    yard.child(child)
    out, _ = child.communicate(timeout=120)
    assert out.decode().strip() == "[]"


def test_node_child_process_with_inherited_stdio_drops_the_descriptor_which_is_why_pnpm_does(yard: Yard, tmp_path: Path) -> None:
    """The cause of the pnpm result: node's own `spawnSync(..., {stdio: "inherit"})` closes every descriptor above 2."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not on PATH")
    if not _runnable([node, "--version"], tmp_path):
        pytest.skip("node does not start in a plain folder here")
    script = tmp_path / "relay.js"
    script.write_text(
        "const { spawnSync } = require('child_process');\nspawnSync(process.argv[2], process.argv.slice(3), { stdio: 'inherit' });\n",
        encoding="utf-8",
    )
    sock = yard.keep(hold(preferred_port("any-dev-tests", "node", "handoff")))
    child = spawn_with_socket([node, str(script), sys.executable, yard.child_server, "fds", FD], sock, cwd=tmp_path, stdout=subprocess.PIPE)
    yard.child(child)
    out, _ = child.communicate(timeout=120)
    assert out.decode().strip() == "[]"
