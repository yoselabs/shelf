from __future__ import annotations

import posixpath
import subprocess
import sys
from typing import TYPE_CHECKING

from blueprint import code_files, findings, gate_py
from blueprint.profile import load_state

if TYPE_CHECKING:
    from pathlib import Path

_PACKAGES = "packages"
_TIMEOUT = 3600.0


def _reached_packages(folder: Path) -> list[str] | None:
    done = subprocess.run(
        [sys.executable, "-m", "gate_runner_python", _PACKAGES], cwd=folder, capture_output=True, text=True, check=False, timeout=_TIMEOUT
    )
    return done.stdout.split() if done.returncode == 0 else None


def _changed(folder: Path) -> list[str] | None:
    return gate_py.changed(folder, [gate_py.everywhere(folder)], (), scope="changed")


def selected(folder: Path) -> list[str] | None:
    files = gate_py.code(folder, code_files.PYTHON)
    if files is None or not (folder / _PACKAGES).is_dir():
        return files
    reached = _reached_packages(folder)
    every = {p.parent.name for p in sorted((folder / _PACKAGES).glob("*/pyproject.toml"))}
    if reached is None or every <= set(reached):
        return files
    prefixes = tuple(f"{_PACKAGES}/{name}/" for name in reached)
    outside = [f for f in files if not f.startswith(f"{_PACKAGES}/")]
    if not reached:
        picked = _changed(folder)
        if picked is not None and not set(outside) & set(picked):
            outside = list[str]()
    return sorted([*(f for f in files if f.startswith(prefixes)), *outside]) if reached else outside


def search_paths(folder: Path) -> list[str]:
    top, prefix = gate_py.anchor(folder)
    out = list[str]()
    for module in load_state(top).modules:
        if module.stack == code_files.PYTHON and module.path != "." and not (top / module.path / "pyproject.toml").is_file():
            out += ["--search-path", "../" * prefix.count("/") + module.path]
    return out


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
    return findings.judge(top, findings.pyrefly(top, folder, [*search_paths(folder), *files]), read)
