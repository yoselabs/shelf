from __future__ import annotations

import posixpath
import sys
from typing import TYPE_CHECKING

import stream_proc

from blueprint import code_files, findings, gate_py
from blueprint.projects import python_members

if TYPE_CHECKING:
    from pathlib import Path

_TIMEOUT = 3600.0


def _reached_packages(folder: Path) -> list[str] | None:
    done = stream_proc.completed(
        [sys.executable, "-m", "gate_runner_python", "packages"], cwd=folder, capture_output=True, text=True, check=False, timeout=_TIMEOUT
    )
    return done.stdout.split() if done.returncode == 0 else None


def _changed(folder: Path) -> list[str] | None:
    return gate_py.changed(folder, [gate_py.everywhere(folder)], (), scope="changed")


def selected(folder: Path) -> list[str] | None:
    files = gate_py.code(folder, code_files.PYTHON)
    members = python_members(folder)
    if files is None or not members:
        return files
    reached = _reached_packages(folder)
    every = set(members)
    if reached is None or every <= set(reached):
        return files
    prefixes = tuple(f"{members[name]}/" for name in reached if name in members)
    outside = [f for f in files if not f.startswith(tuple(f"{path}/" for path in members.values()))]
    if not reached:
        picked = _changed(folder)
        if picked is not None and not set(outside) & set(picked):
            outside = list[str]()
    return sorted([*(f for f in files if f.startswith(prefixes)), *outside]) if reached else outside


def typecheck(folder: Path, *, whole: bool) -> int:
    files = gate_py.code(folder, code_files.PYTHON) if whole else selected(folder)
    if files is None:
        sys.stderr.write("typecheck: git cannot list the files of this repository\n")
        return 2
    if not files:
        sys.stdout.write("skipped typecheck: no Python file reached\n")
        return 0
    sys.stdout.write(f"gate-note: {len(files)} files\n")
    top, prefix = gate_py.anchor(folder)
    read = None if whole else [posixpath.normpath(f"{prefix}{f}") for f in files]
    return findings.judge(top, findings.pyrefly(top, folder, files, search_paths=gate_py.search_paths(folder)), read)
