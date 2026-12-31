from __future__ import annotations

import sys
from typing import TYPE_CHECKING

import stream_proc

from blueprint import code_files, gate_py

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

_TIMEOUT = 3600.0
_CONFIGS = (".shellcheckrc",)


def shellcheck(repo: Path, env: Mapping[str, str], *, whole: bool) -> int:
    if env.get("SHELLCHECK_OPTS", "").strip():
        sys.stderr.write("scripts: SHELLCHECK_OPTS can weaken shellcheck; remove it\n")
        return 2
    files = code_files.listed(repo, code_files.SHELL)
    if files is None:
        sys.stderr.write("scripts: git cannot list the files of this repository\n")
        return 2
    files = code_files.authored(files, repo)
    if not whole and (picked := gate_py.changed(repo, ["*"], _CONFIGS, scope="changed")) is not None:
        files = [f for f in files if f in set(picked)]
    if not files:
        sys.stdout.write("skipped scripts: no shell script changed\n")
        return 0
    sys.stdout.write(f"gate-note: {len(files)} files\n")
    sys.stdout.flush()
    try:
        done = stream_proc.completed(
            ["shellcheck", *files], cwd=repo, env=env, capture_output=True, text=True, check=False, timeout=_TIMEOUT
        )
        sys.stdout.write(done.stdout)
        sys.stderr.write(done.stderr)
        return done.returncode or int(bool(done.stdout.strip() or done.stderr.strip()))
    except FileNotFoundError:
        sys.stderr.write("scripts: shellcheck is not installed -- run just tools\n")
        return 2
