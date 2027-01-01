from __future__ import annotations

import os
import signal
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest
from stream_proc import alive, completed, completed_text

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("cancellation", ["timeout", "interrupt", "terminate"])
def test_cancellation_stops_a_grandchild_that_started_its_own_session(tmp_path: Path, cancellation: str) -> None:
    identity = tmp_path / "pid"
    grandchild = (
        f"import os,time; open({str(identity) + '.tmp'!r}, 'w').write(str(os.getpid())); "
        f"os.replace({str(identity) + '.tmp'!r}, {str(identity)!r}); time.sleep(60)"
    )
    code = (
        "import os,signal,subprocess,sys,time\n"
        f"p = subprocess.Popen([sys.executable, '-c', {grandchild!r}], start_new_session=True)\n"
        f"while not os.path.exists({str(identity)!r}): time.sleep(0.01)\n"
        "print('ready', flush=True)\n"
        + {
            "interrupt": "os.kill(os.getppid(), signal.SIGINT)\n",
            "terminate": "os.kill(os.getppid(), signal.SIGTERM)\n",
        }.get(cancellation, "")
        + "time.sleep(60)\n"
    )
    previous = signal.signal(signal.SIGTERM, signal.SIG_DFL)
    try:
        expected = {"timeout": subprocess.TimeoutExpired, "interrupt": KeyboardInterrupt, "terminate": SystemExit}[cancellation]
        with pytest.raises(expected) as caught:
            completed_text([sys.executable, "-c", code], capture_output=True, timeout=10)
        assert signal.getsignal(signal.SIGTERM) == signal.SIG_DFL
        if cancellation == "terminate":
            assert isinstance(caught.value, SystemExit)
            assert caught.value.code == 128 + signal.SIGTERM
        if cancellation == "timeout":
            assert isinstance(caught.value, subprocess.TimeoutExpired)
            assert caught.value.output == b"ready\n"
        assert identity.is_file()
        assert not alive(int(identity.read_text()))
    finally:
        signal.signal(signal.SIGTERM, previous)
        if identity.is_file() and alive(pid := int(identity.read_text())):
            os.kill(pid, signal.SIGKILL)


@pytest.mark.parametrize("text", [False, True])
def test_completed_preserves_input_output_and_exit_status(*, text: bool) -> None:
    done = (completed_text if text else completed)(
        [sys.executable, "-c", "import sys; sys.stdout.write(sys.stdin.read()); sys.stderr.write('err'); sys.exit(7)"],
        input="hello" if text else b"hello",
        capture_output=True,
        timeout=10,
    )
    assert done.returncode == 7
    assert done.stdout == ("hello" if text else b"hello")
    assert done.stderr == ("err" if text else b"err")


def test_inherited_output_and_checked_exit_keep_subprocess_semantics(capfd: pytest.CaptureFixture[str]) -> None:
    done = completed([sys.executable, "-c", "print('inherited')"], timeout=10)
    assert done.returncode == 0
    assert done.stdout is None
    assert capfd.readouterr().out == "inherited\n"
    with pytest.raises(subprocess.CalledProcessError) as caught:
        completed_text([sys.executable, "-c", "print('failed'); raise SystemExit(7)"], capture_output=True, check=True, timeout=10)
    assert caught.value.returncode == 7
    assert caught.value.stdout == "failed\n"
