from __future__ import annotations

import io
import os
import subprocess
from contextlib import chdir, contextmanager, redirect_stderr, redirect_stdout
from typing import TYPE_CHECKING

from gate_runner.cli import main as gate_main

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Mapping
    from pathlib import Path

    from blueprint.testing import Repo


@contextmanager
def environment(root: Path, env: Mapping[str, str]) -> Generator[None]:
    before = dict(os.environ)
    with chdir(root):
        os.environ.clear()
        os.environ.update(env)
        try:
            yield
        finally:
            os.environ.clear()
            os.environ.update(before)


def call(repo: Repo, argv: list[str], invoke: Callable[[], int]) -> subprocess.CompletedProcess[str]:
    out, err = io.StringIO(), io.StringIO()
    with environment(repo.root, repo.env), redirect_stdout(out), redirect_stderr(err):
        try:
            code = invoke()
        except SystemExit as error:
            code = error.code if isinstance(error.code, int) else 1
    return subprocess.CompletedProcess(argv, code, out.getvalue(), err.getvalue())


def gate_execute(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
    if cmd[1:3] == ["-m", "gate_runner"]:
        out = io.StringIO()
        with environment(cwd, env), redirect_stdout(out):
            code = gate_main(cmd[3:], stdin=io.StringIO(stdin or ""))
        return code, out.getvalue()
    done = subprocess.run(cmd, cwd=cwd, env=env, input=stdin, stdout=subprocess.PIPE if stdin is None else None, text=True, check=False)
    return done.returncode, done.stdout or ""
