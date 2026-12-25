"""The commit hook, one process: `blueprint gate hook`.

Five hooks each started `uv run` (secret scan, guard, preset drift, ruff check, ruff format): five interpreter starts a commit, on a
machine where every file open is slow. One entry runs the same checks over the staged files, in order, and returns the worst exit code.
Every check still runs after one fails, so a commit shows everything to fix at once.

| check | judges | when |
|---|---|---|
| secret scan | the index | always |
| guard | the staged pyproject.toml | always (a clean pass when none is staged) |
| preset drift | the repo's lint config | only when pyproject.toml is staged |
| ruff check, ruff format --check | the staged Python files of `blueprint.code_files` | when one is staged |

A git failure reading the index fails the hook (exit 2): a hook that cannot see the staged files must not pass.
"""

from __future__ import annotations

import posixpath
import subprocess
import sys
from typing import TYPE_CHECKING

from blueprint import code_files, gate_py, guard, preset, secret_scan, toolchain

if TYPE_CHECKING:
    from pathlib import Path

_GIT_TIMEOUT = 60
_RUFF_TIMEOUT = 600


def _staged(repo: Path) -> list[str]:
    """Paths added, copied, modified or renamed in the index (never a deleted one); raises `_GitFailedError`."""
    done = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        timeout=_GIT_TIMEOUT,
    )
    if done.returncode != 0:
        raise secret_scan.ScanError(done.stderr.strip() or f"exit {done.returncode}")
    return [p for p in done.stdout.split("\0") if p]


def _secrets(repo: Path) -> int:
    try:
        leaks = secret_scan.scan_staged(repo)
    except secret_scan.ScanError as error:
        sys.stderr.write(f"secret scan: {error}\n")
        return 2
    for leak in leaks:
        sys.stderr.write(f"secret scan: {leak}\n")
    if leaks:
        sys.stderr.write(
            "secret scan: rotate what leaked (it is in git history once committed); a false positive goes in .config/gitleaks.toml\n"
        )
    return 1 if leaks else 0


def _run_ruff(folder: Path, files: list[str]) -> int:
    code = 0
    for args in (["check"], ["format", "--check"]):
        done = subprocess.run(
            [*toolchain.for_stack("python").argv("ruff", folder), *args, "--no-force-exclude", *files],
            cwd=folder,
            capture_output=True,
            text=True,
            check=False,
            timeout=_RUFF_TIMEOUT,
        )
        sys.stdout.write(done.stdout)
        sys.stderr.write(done.stderr)
        code = max(code, done.returncode)
    return code


def run(repo: Path) -> int:
    """The worst exit code of the checks the staged files call for."""
    try:
        staged = _staged(repo)
    except (secret_scan.ScanError, OSError, subprocess.SubprocessError) as error:
        sys.stderr.write(f"hook: git diff --cached failed ({error}): the staged files are unknown, so the commit is refused\n")
        return 2
    codes = [_secrets(repo), guard.check(committed=False)]
    folder = gate_py.manifest(repo).parent
    base = folder.relative_to(repo).as_posix()
    if ("pyproject.toml" if base == "." else f"{base}/pyproject.toml") in staged:
        codes.append(preset.check(repo))
    # The staged files among those the lint step reads, run where it runs, so both read the same config.
    every = set(gate_py.code(folder, code_files.PYTHON) or [])
    if python := [p for p in (posixpath.relpath(s, base) for s in staged) if p in every]:
        codes.append(_run_ruff(folder, python))
    return max(codes)
