from __future__ import annotations

import subprocess
import sys
from typing import TYPE_CHECKING

from blueprint import code_files, gate_py

if TYPE_CHECKING:
    from pathlib import Path

_TIMEOUT = 3600.0
_CONFIGS = (".shellcheckrc",)


def shellcheck(repo: Path, *, whole: bool) -> int:
    files = code_files.listed(repo, code_files.SHELL)
    if files is None:
        sys.stderr.write("scripts: git cannot list the files of this repository\n")
        return 2
    if not whole and (picked := gate_py.changed(repo, ["*"], _CONFIGS, scope="changed")) is not None:
        files = [f for f in files if f in set(picked)]
    if not files:
        sys.stdout.write("skipped scripts: no shell script changed\n")
        return 0
    sys.stdout.write(f"gate-note: {len(files)} files\n")
    sys.stdout.flush()
    try:
        return subprocess.run(["shellcheck", *files], cwd=repo, check=False, timeout=_TIMEOUT).returncode
    except FileNotFoundError:
        sys.stderr.write("scripts: shellcheck is not installed -- run just tools\n")
        return 2
