"""`blueprint gate typecheck`: pyrefly over every Python code file, each passed by name (shelf-qoh5.2).

Project mode read only `project-includes` and skipped hidden folders, and a file outside the config's folder got pyrefly's default
configuration, which reports nothing. Naming every file under the stack's one config closes all three.

In a workspace only the packages the change reaches are read (`gate_runner_python packages`: their own files and everything depending
on them), plus the files outside `packages/` when a package is reached or one of them changed. Pyrefly has no incremental mode: cost
scales with the files read.
"""

from __future__ import annotations

import subprocess
import sys
from typing import TYPE_CHECKING

from blueprint import code_files, gate_py, toolchain
from blueprint.profile import load_state

if TYPE_CHECKING:
    from pathlib import Path

_PACKAGES = "packages"
_TIMEOUT = 3600.0


def _reached_packages(folder: Path) -> list[str] | None:
    """The workspace packages the change reaches; None when the adapter is absent or cannot tell (the caller then reads all)."""
    done = subprocess.run(
        [sys.executable, "-m", "gate_runner_python", _PACKAGES], cwd=folder, capture_output=True, text=True, check=False, timeout=_TIMEOUT
    )
    return done.stdout.split() if done.returncode == 0 else None


def _changed(folder: Path) -> list[str] | None:
    """The files changed against the base, relative to the stack folder; None when that cannot be told."""
    return gate_py.changed(folder, [gate_py.everywhere(folder)], (), scope="changed")


def selected(folder: Path) -> list[str] | None:
    """The files the per-commit check reads; None when git cannot list them."""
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


def _search_paths(folder: Path) -> list[str]:
    """A python module with no project file imports its siblings by bare name: its folder goes on the search path."""
    top, prefix = gate_py.anchor(folder)
    out = list[str]()
    for module in load_state(top).modules:
        if module.stack == code_files.PYTHON and module.path != "." and not (top / module.path / "pyproject.toml").is_file():
            out += ["--search-path", "../" * prefix.count("/") + module.path]
    return out


def typecheck(folder: Path, *, whole: bool) -> int:
    """Pyrefly's exit code over the selected files, under the stack's own `pyproject.toml`."""
    files = gate_py.code(folder, code_files.PYTHON) if whole else selected(folder)
    if files is None:
        sys.stderr.write("typecheck: git cannot list the files of this repository\n")
        return 2
    if not files:
        sys.stdout.write("skipped typecheck: no Python file reached\n")
        return 0
    sys.stdout.write(f"gate-note: {len(files)} files\n")
    sys.stdout.flush()
    cmd = [*toolchain.for_stack("python").argv("pyrefly", folder), "check", "--config", "pyproject.toml", *_search_paths(folder), *files]
    return subprocess.run(cmd, cwd=folder, check=False, timeout=_TIMEOUT).returncode
