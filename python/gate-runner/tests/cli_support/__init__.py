from __future__ import annotations

import io
import os
import signal
import subprocess
from contextlib import redirect_stderr, redirect_stdout
from typing import TYPE_CHECKING

import pytest
from gate_runner.cli import main

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from gate_runner.execution import Execution


def run_gate_cli(
    argv: Sequence[str], *, cwd: Path, env: Mapping[str, str], execution: Execution | None = None
) -> subprocess.CompletedProcess[str]:
    handlers = {number: signal.getsignal(number) for number in (signal.SIGTERM, signal.SIGHUP)}
    with io.BytesIO() as stdout, io.BytesIO() as stderr:
        out, err = io.TextIOWrapper(stdout, encoding="utf-8"), io.TextIOWrapper(stderr, encoding="utf-8")
        try:
            with pytest.MonkeyPatch.context() as patch, redirect_stdout(out), redirect_stderr(err):
                patch.chdir(cwd)
                for name in os.environ.keys() - env.keys():
                    patch.delenv(name)
                for name, value in env.items():
                    patch.setenv(name, value)
                try:
                    code = main(argv, execution=execution)
                except SystemExit as stopped:
                    code = stopped.code
                assert isinstance(code, int)
            out.flush()
            err.flush()
            return subprocess.CompletedProcess(list(argv), code, stdout.getvalue().decode(), stderr.getvalue().decode())
        finally:
            for number, handler in handlers.items():
                signal.signal(number, handler)
            out.detach()
            err.detach()
